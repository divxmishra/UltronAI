"""Authentication business logic. Deterministic; no AI involvement (CLAUDE.md §5, §11)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.domains.auth import rate_limit as rl
from app.domains.auth.models import (
    AuthIdentity,
    OneTimeToken,
    SecurityEvent,
    TokenPurpose,
    User,
    UserSession,
    UserStatus,
)
from app.domains.auth.security import (
    anonymise,
    hash_password,
    needs_rehash,
    new_token,
    password_problems,
    token_hash,
    verify_password,
)
from app.domains.email import service as email_service
from app.domains.email.service import PendingEmail
from app.providers.email_smtp import OutgoingEmail

VERIFY_TTL = timedelta(hours=24)
RESET_TTL = timedelta(hours=1)
SESSION_TOUCH_INTERVAL = timedelta(minutes=5)

INVALID_LINK = "This link is invalid or has expired. Request a new one."
BAD_CREDENTIALS = "Email or password is incorrect."


@dataclass(frozen=True, slots=True)
class IssuedSession:
    session: UserSession
    token: str
    csrf_token: str


@dataclass(slots=True)
class Outcome:
    """Result of a service call: emails to send after commit, optional new session."""

    emails: list[PendingEmail]
    issued: IssuedSession | None = None
    user: User | None = None


def now() -> datetime:
    return datetime.now(UTC)


def normalise_email(email: str) -> str:
    return email.strip().lower()


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == normalise_email(email)))


def record_event(
    db: Session, event_type: str, *, user_id: uuid.UUID | None = None, **details: Any
) -> None:
    db.add(SecurityEvent(event_type=event_type, user_id=user_id, details=details))


def _password_error(problems: list[str]) -> AppError:
    return AppError(
        422,
        "validation_error",
        "Some fields need attention.",
        details=[{"field": "password", "message": p} for p in problems],
    )


def _issue_token(
    db: Session,
    user: User,
    purpose: TokenPurpose,
    ttl: timedelta,
    *,
    pending_hash: str | None = None,
) -> str:
    token = new_token()
    db.add(
        OneTimeToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=token_hash(token),
            expires_at=now() + ttl,
            pending_password_hash=pending_hash,
        )
    )
    return token


def _invalidate_tokens(db: Session, user_id: uuid.UUID, purpose: TokenPurpose) -> None:
    db.execute(
        update(OneTimeToken)
        .where(
            OneTimeToken.user_id == user_id,
            OneTimeToken.purpose == purpose,
            OneTimeToken.used_at.is_(None),
        )
        .values(used_at=now())
    )


def _consume_token(db: Session, token: str, purpose: TokenPurpose) -> OneTimeToken:
    row = db.scalar(
        select(OneTimeToken)
        .where(OneTimeToken.token_hash == token_hash(token), OneTimeToken.purpose == purpose)
        .with_for_update()
    )
    if row is None or row.used_at is not None or row.expires_at <= now():
        raise AppError(400, "invalid_token", INVALID_LINK)
    row.used_at = now()
    return row


def _link(settings: Settings, route: str, token: str) -> str:
    # Token travels in the URL fragment: never sent to the server, never in access logs.
    return f"{settings.public_base_url.rstrip('/')}/app/#/{route}?token={token}"


def _email(
    db: Session, *, key: str, user: User, template: str, subject: str, text: str
) -> PendingEmail | None:
    return email_service.enqueue(
        db,
        idempotency_key=key,
        user_id=user.id,
        template=template,
        message=OutgoingEmail(to=user.email, subject=subject, text=text),
    )


def create_session(
    db: Session, user: User, settings: Settings, user_agent: str | None
) -> IssuedSession:
    token, csrf = new_token(), new_token()
    session = UserSession(
        user_id=user.id,
        token_hash=token_hash(token),
        csrf_hash=token_hash(csrf),
        user_agent=(user_agent or "")[:200] or None,
        expires_at=now() + timedelta(days=settings.session_absolute_days),
    )
    db.add(session)
    user.last_login_at = now()
    user.inactivity_notice_at = None
    db.flush()
    return IssuedSession(session, token, csrf)


# --- Registration and verification ---------------------------------------------------------


def register(
    db: Session, settings: Settings, *, email: str, password: str, display_name: str | None, ip: str
) -> Outcome:
    rl.hit(db, rl.REGISTER_PER_IP, anonymise(ip, settings.secret_key.get_secret_value()))
    email = normalise_email(email)
    problems = password_problems(password, email)
    if problems:
        raise _password_error(problems)

    emails: list[PendingEmail] = []
    user = find_user_by_email(db, email)
    bucket = now().strftime("%Y%m%d%H")
    if user is not None and user.is_verified:
        # Don't reveal the account exists in the response; tell the inbox owner instead.
        pending = _email(
            db,
            key=f"already-registered:{user.id}:{bucket}",
            user=user,
            template="already_registered",
            subject="You already have an ULTRON AI account",
            text=(
                "Someone (hopefully you) tried to create an ULTRON AI account with this email.\n\n"
                "You already have an account. Sign in, or reset your password if you've "
                "forgotten it:\n"
                f"{settings.public_base_url.rstrip('/')}/app/#/login\n\n"
                "If this wasn't you, you can ignore this email. Your account has not changed."
            ),
        )
        if pending:
            emails.append(pending)
        record_event(db, "register_existing_account", user_id=user.id)
        db.commit()
        return Outcome(emails)

    if user is None:
        user = User(email=email, display_name=(display_name or "").strip() or None)
        db.add(user)
        db.flush()
    elif display_name:
        user.display_name = display_name.strip() or user.display_name

    # Only the most recent sign-up link is valid; its password applies on verification.
    _invalidate_tokens(db, user.id, TokenPurpose.VERIFY_EMAIL)
    token = _issue_token(
        db, user, TokenPurpose.VERIFY_EMAIL, VERIFY_TTL, pending_hash=hash_password(password)
    )
    pending = _email(
        db,
        key=f"verify:{token_hash(token)}",
        user=user,
        template="verify_email",
        subject="Confirm your email for ULTRON AI",
        text=(
            "Welcome to ULTRON AI.\n\n"
            "Confirm your email to finish creating your account:\n"
            f"{_link(settings, 'verify', token)}\n\n"
            "This link works once and expires in 24 hours. "
            "If you didn't sign up, ignore this email."
        ),
    )
    if pending:
        emails.append(pending)
    record_event(db, "register_requested", user_id=user.id)
    db.commit()
    return Outcome(emails)


def verify_email(
    db: Session, settings: Settings, *, token: str, ip: str, user_agent: str | None
) -> Outcome:
    rl.hit(db, rl.TOKEN_PER_IP, anonymise(ip, settings.secret_key.get_secret_value()))
    row = _consume_token(db, token, TokenPurpose.VERIFY_EMAIL)
    user = db.get(User, row.user_id)
    if user is None or row.pending_password_hash is None:
        raise AppError(400, "invalid_token", INVALID_LINK)
    if user.status != UserStatus.ACTIVE:
        raise AppError(403, "account_restricted", "This account is temporarily restricted.")
    user.email_verified_at = user.email_verified_at or now()
    user.password_hash = row.pending_password_hash
    _invalidate_tokens(db, user.id, TokenPurpose.VERIFY_EMAIL)
    issued = create_session(db, user, settings, user_agent)
    record_event(db, "email_verified", user_id=user.id)
    db.commit()
    return Outcome([], issued, user)


def resend_verification(db: Session, settings: Settings, *, email: str, ip: str) -> Outcome:
    secret = settings.secret_key.get_secret_value()
    rl.hit(db, rl.EMAIL_PER_IP, anonymise(ip, secret))
    rl.hit(db, rl.EMAIL_PER_ACCOUNT, anonymise(normalise_email(email), secret))
    user = find_user_by_email(db, email)
    emails: list[PendingEmail] = []
    if user is None or user.is_verified:
        return Outcome(emails)  # Same response either way (no enumeration).
    latest = db.scalar(
        select(OneTimeToken)
        .where(
            OneTimeToken.user_id == user.id,
            OneTimeToken.purpose == TokenPurpose.VERIFY_EMAIL,
            OneTimeToken.used_at.is_(None),
            OneTimeToken.expires_at > now(),
        )
        .order_by(OneTimeToken.created_at.desc())
    )
    if latest is None or latest.pending_password_hash is None:
        pending = _email(
            db,
            key=f"signup-expired:{user.id}:{now().strftime('%Y%m%d%H')}",
            user=user,
            template="signup_expired",
            subject="Your ULTRON AI sign-up link expired",
            text=(
                "Your sign-up link has expired. Please sign up again to get a new one:\n"
                f"{settings.public_base_url.rstrip('/')}/app/#/register"
            ),
        )
    else:
        hash_to_carry = latest.pending_password_hash
        _invalidate_tokens(db, user.id, TokenPurpose.VERIFY_EMAIL)
        token = _issue_token(
            db, user, TokenPurpose.VERIFY_EMAIL, VERIFY_TTL, pending_hash=hash_to_carry
        )
        pending = _email(
            db,
            key=f"verify:{token_hash(token)}",
            user=user,
            template="verify_email",
            subject="Confirm your email for ULTRON AI",
            text=(
                "Here's a new link to confirm your email:\n"
                f"{_link(settings, 'verify', token)}\n\n"
                "This link works once and expires in 24 hours."
            ),
        )
    if pending:
        emails.append(pending)
    db.commit()
    return Outcome(emails)


# --- Login, logout, sessions ---------------------------------------------------------------


def login(
    db: Session, settings: Settings, *, email: str, password: str, ip: str, user_agent: str | None
) -> Outcome:
    secret = settings.secret_key.get_secret_value()
    rl.hit(db, rl.LOGIN_PER_IP, anonymise(ip, secret))
    rl.hit(db, rl.LOGIN_PER_ACCOUNT, anonymise(normalise_email(email), secret))
    user = find_user_by_email(db, email)
    # Always run one argon2 verification so timing doesn't reveal whether the account exists.
    ok = verify_password(password, user.password_hash if user else None)
    if user is None or not ok:
        record_event(
            db, "login_failed", user_id=user.id if user else None, ip=anonymise(ip, secret)
        )
        db.commit()
        raise AppError(401, "invalid_credentials", BAD_CREDENTIALS)
    if user.status != UserStatus.ACTIVE:
        raise AppError(403, "account_restricted", "This account is temporarily restricted.")
    assert user.password_hash is not None
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    issued = create_session(db, user, settings, user_agent)
    record_event(db, "login_succeeded", user_id=user.id, ip=anonymise(ip, secret))
    db.commit()
    return Outcome([], issued, user)


def resolve_session(db: Session, settings: Settings, token: str) -> UserSession | None:
    session = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
    if session is None or session.revoked_at is not None:
        return None
    t = now()
    if (
        session.expires_at <= t
        or session.last_seen_at + timedelta(days=settings.session_idle_days) <= t
    ):
        return None
    if t - session.last_seen_at >= SESSION_TOUCH_INTERVAL:
        session.last_seen_at = t
        db.commit()
    return session


def revoke_session(db: Session, session: UserSession, reason: str) -> None:
    if session.revoked_at is None:
        session.revoked_at = now()
        record_event(db, "session_revoked", user_id=session.user_id, reason=reason)


def revoke_all_sessions(
    db: Session, user_id: uuid.UUID, *, except_id: uuid.UUID | None = None, reason: str
) -> int:
    stmt = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if except_id is not None:
        stmt = stmt.where(UserSession.id != except_id)
    result = db.execute(stmt.values(revoked_at=now()))
    count = int(getattr(result, "rowcount", 0) or 0)
    record_event(db, "sessions_revoked", user_id=user_id, count=count, reason=reason)
    return count


def list_sessions(db: Session, user_id: uuid.UUID) -> list[UserSession]:
    t = now()
    return list(
        db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > t,
            )
            .order_by(UserSession.last_seen_at.desc())
        )
    )


def reauthenticate(
    db: Session, settings: Settings, session: UserSession, user: User, password: str
) -> None:
    rl.hit(db, rl.REAUTH_PER_SESSION, str(session.id))
    if not verify_password(password, user.password_hash):
        record_event(db, "reauth_failed", user_id=user.id)
        db.commit()
        raise AppError(401, "invalid_credentials", "That password is incorrect.")
    session.reauthenticated_at = now()
    record_event(db, "reauthenticated", user_id=user.id)
    db.commit()


def has_recent_reauth(settings: Settings, session: UserSession) -> bool:
    at = session.reauthenticated_at
    return at is not None and now() - at <= timedelta(minutes=settings.reauth_window_minutes)


# --- Passwords -------------------------------------------------------------------------------


def forgot_password(db: Session, settings: Settings, *, email: str, ip: str) -> Outcome:
    secret = settings.secret_key.get_secret_value()
    rl.hit(db, rl.EMAIL_PER_IP, anonymise(ip, secret))
    rl.hit(db, rl.EMAIL_PER_ACCOUNT, anonymise(normalise_email(email), secret))
    user = find_user_by_email(db, email)
    emails: list[PendingEmail] = []
    if user is None or not user.is_verified or user.status != UserStatus.ACTIVE:
        return Outcome(emails)  # Identical response (no enumeration).
    _invalidate_tokens(db, user.id, TokenPurpose.RESET_PASSWORD)
    token = _issue_token(db, user, TokenPurpose.RESET_PASSWORD, RESET_TTL)
    pending = _email(
        db,
        key=f"reset:{token_hash(token)}",
        user=user,
        template="reset_password",
        subject="Reset your ULTRON AI password",
        text=(
            "Use this link to choose a new password:\n"
            f"{_link(settings, 'reset', token)}\n\n"
            "It works once and expires in 1 hour. If you didn't ask for this, ignore this email "
            "— your password has not changed."
        ),
    )
    if pending:
        emails.append(pending)
    record_event(db, "password_reset_requested", user_id=user.id)
    db.commit()
    return Outcome(emails)


def reset_password(
    db: Session, settings: Settings, *, token: str, password: str, ip: str, user_agent: str | None
) -> Outcome:
    rl.hit(db, rl.TOKEN_PER_IP, anonymise(ip, settings.secret_key.get_secret_value()))
    row = _consume_token(db, token, TokenPurpose.RESET_PASSWORD)
    user = db.get(User, row.user_id)
    if user is None:
        raise AppError(400, "invalid_token", INVALID_LINK)
    problems = password_problems(password, user.email)
    if problems:
        db.rollback()  # keep the token usable so the user can retry with a better password
        raise _password_error(problems)
    if user.status != UserStatus.ACTIVE:
        raise AppError(403, "account_restricted", "This account is temporarily restricted.")
    user.password_hash = hash_password(password)
    _invalidate_tokens(db, user.id, TokenPurpose.RESET_PASSWORD)
    revoke_all_sessions(db, user.id, reason="password_reset")
    issued = create_session(db, user, settings, user_agent)
    record_event(db, "password_reset_completed", user_id=user.id)
    db.commit()
    return Outcome([], issued, user)


def change_password(
    db: Session, settings: Settings, *, session: UserSession, user: User, current: str, new: str
) -> None:
    rl.hit(db, rl.REAUTH_PER_SESSION, str(session.id))
    if not verify_password(current, user.password_hash):
        record_event(db, "password_change_failed", user_id=user.id)
        db.commit()
        raise AppError(
            401,
            "invalid_credentials",
            "Your current password is incorrect.",
            details=[{"field": "current_password", "message": "Incorrect password."}],
        )
    problems = password_problems(new, user.email)
    if problems:
        raise _password_error(problems)
    user.password_hash = hash_password(new)
    revoke_all_sessions(db, user.id, except_id=session.id, reason="password_changed")
    record_event(db, "password_changed", user_id=user.id)
    db.commit()


# --- Data-rights notices (see app.domains.privacy) -------------------------------------------


def send_inactivity_notice(
    db: Session, settings: Settings, user: User, *, deletion_on: datetime
) -> None:
    """Warn before the inactive-account deletion; sent once, cleared by the next sign-in."""
    when = deletion_on.strftime("%d %B %Y")
    pending = _email(
        db,
        key=f"inactivity:{user.id}:{deletion_on.date().isoformat()}",
        user=user,
        template="inactivity_notice",
        subject="Your ULTRON AI account will be deleted if unused",
        text=(
            f"You haven't signed in to ULTRON AI for a long time. On or after {when} your "
            "account and its data will be deleted.\n\n"
            "To keep it, just sign in:\n"
            f"{settings.public_base_url.rstrip('/')}/app/#/login\n\n"
            "To keep a copy of your data first, sign in and use Settings → Data and privacy → "
            "Export my data."
        ),
    )
    user.inactivity_notice_at = now()
    db.commit()
    if pending:
        from app.db.session import new_session

        email_service.deliver(pending, new_session)


def account_deleted_email(db: Session, settings: Settings, user: User) -> PendingEmail | None:
    """Queued before the account row is removed; the delivery record keeps no address."""
    pending = email_service.enqueue(
        db,
        idempotency_key=f"account-deleted:{user.id}",
        user_id=None,
        template="account_deleted",
        message=OutgoingEmail(
            to=user.email,
            subject="Your ULTRON AI account has been deleted",
            text=(
                "Your ULTRON AI account and its data have been deleted from our systems.\n\n"
                f"Encrypted backups that may still hold a copy expire within "
                f"{settings.backup_retention_days} days. If a backup is ever restored, your "
                "deletion is applied again before the service resumes.\n\n"
                "If you didn't do this, reply to this email or contact support immediately."
            ),
        ),
    )
    db.commit()
    return pending


# --- Google sign-in (decision 0017) ---------------------------------------------------------

GOOGLE = "google"


def google_identity(db: Session, user_id: uuid.UUID) -> AuthIdentity | None:
    return db.scalar(
        select(AuthIdentity).where(AuthIdentity.user_id == user_id, AuthIdentity.provider == GOOGLE)
    )


def google_sign_in(
    db: Session,
    settings: Settings,
    *,
    subject: str,
    email: str,
    name: str | None,
    ip: str,
    user_agent: str | None,
) -> Outcome:
    """Sign in with a Google identity whose email Google has verified.

    Known identity → that account. Otherwise an account with the same email is linked.
    If that account never verified its email, whoever created it may not own the address
    (pre-account-takeover), so its password and sessions are removed first. Otherwise a new
    account is created with no password.
    """
    secret = settings.secret_key.get_secret_value()
    rl.hit(db, rl.LOGIN_PER_IP, anonymise(ip, secret))
    identity = db.scalar(
        select(AuthIdentity).where(AuthIdentity.provider == GOOGLE, AuthIdentity.subject == subject)
    )
    if identity is not None:
        user = db.get(User, identity.user_id)
        assert user is not None
    else:
        user = find_user_by_email(db, email)
        if user is None:
            user = User(
                email=normalise_email(email),
                email_verified_at=now(),
                password_hash=None,
                display_name=name,
            )
            db.add(user)
            db.flush()
            record_event(db, "account_created", user_id=user.id, method=GOOGLE)
        else:
            if google_identity(db, user.id) is not None:
                # The account is already linked to a different Google account.
                raise AppError(
                    409,
                    "google_account_mismatch",
                    "This email's account is linked to a different Google account.",
                )
            if not user.is_verified:
                user.password_hash = None
                revoke_all_sessions(db, user.id, reason="google_link_unverified_account")
                user.email_verified_at = now()
                record_event(db, "unverified_account_secured", user_id=user.id)
        db.add(AuthIdentity(user_id=user.id, provider=GOOGLE, subject=subject))
        record_event(db, "identity_linked", user_id=user.id, provider=GOOGLE)
    if user.status != UserStatus.ACTIVE:
        db.commit()
        raise AppError(403, "account_restricted", "This account is temporarily restricted.")
    if user.display_name is None and name:
        user.display_name = name
    issued = create_session(db, user, settings, user_agent)
    record_event(db, "login_succeeded", user_id=user.id, ip=anonymise(ip, secret), method=GOOGLE)
    db.commit()
    return Outcome([], issued, user)


def google_reauthenticate(db: Session, session: UserSession, user: User, subject: str) -> None:
    """Confirm a sensitive action with the Google account already linked to this user."""
    rl.hit(db, rl.REAUTH_PER_SESSION, str(session.id))
    identity = google_identity(db, user.id)
    if identity is None or identity.subject != subject:
        record_event(db, "reauth_failed", user_id=user.id, method=GOOGLE)
        db.commit()
        raise AppError(
            401, "invalid_credentials", "That Google account isn't the one linked to you."
        )
    session.reauthenticated_at = now()
    record_event(db, "reauthenticated", user_id=user.id, method=GOOGLE)
    db.commit()
