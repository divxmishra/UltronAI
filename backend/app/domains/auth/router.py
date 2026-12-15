"""Auth and account endpoints: /api/v1/auth/* and /api/v1/account/*."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Request, Response

from app.core.errors import AppError
from app.db.session import new_session
from app.domains.auth import service
from app.domains.auth.deps import (
    AppSettings,
    CurrentAuth,
    DbSession,
    clear_session_cookies,
    client_ip,
    ensure_csrf_cookie,
    optional_auth,
    set_session_cookies,
)
from app.domains.auth.models import User
from app.domains.auth.schemas import (
    ChangePasswordIn,
    CsrfOut,
    EmailIn,
    LoginIn,
    MessageOut,
    PasswordIn,
    ProfilePatchIn,
    RegisterIn,
    ResetIn,
    SessionOut,
    SessionStateOut,
    TokenIn,
    UserOut,
)
from app.domains.email.service import deliver

auth_router = APIRouter(prefix="/auth", tags=["auth"])
account_router = APIRouter(prefix="/account", tags=["account"])

CHECK_EMAIL = "If that email can be used, we've sent a link. Check your inbox (and spam folder)."


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        email_verified=user.is_verified,
        created_at=user.created_at,
    )


def _send_after_response(background: BackgroundTasks, outcome: service.Outcome) -> None:
    for pending in outcome.emails:
        background.add_task(deliver, pending, new_session)


def _session_response(
    response: Response, settings: AppSettings, outcome: service.Outcome
) -> SessionStateOut:
    assert outcome.issued is not None and outcome.user is not None
    set_session_cookies(response, settings, outcome.issued)
    return SessionStateOut(user=user_out(outcome.user), csrf_token=outcome.issued.csrf_token)


@auth_router.get("/csrf", response_model=CsrfOut)
def csrf(request: Request, response: Response, db: DbSession, settings: AppSettings) -> CsrfOut:
    ctx = optional_auth(request, db, settings)
    token = ensure_csrf_cookie(request, response, settings)
    response.headers["cache-control"] = "no-store"
    return CsrfOut(csrf_token=token, authenticated=ctx is not None)


@auth_router.post("/register", response_model=MessageOut, status_code=202)
def register(
    body: RegisterIn,
    request: Request,
    background: BackgroundTasks,
    db: DbSession,
    settings: AppSettings,
) -> MessageOut:
    outcome = service.register(
        db,
        settings,
        email=body.email,
        password=body.password,
        display_name=body.display_name,
        ip=client_ip(request),
    )
    _send_after_response(background, outcome)
    return MessageOut(message=CHECK_EMAIL)


@auth_router.post("/verify-email", response_model=SessionStateOut)
def verify_email(
    body: TokenIn, request: Request, response: Response, db: DbSession, settings: AppSettings
) -> SessionStateOut:
    outcome = service.verify_email(
        db,
        settings,
        token=body.token,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return _session_response(response, settings, outcome)


@auth_router.post("/resend-verification", response_model=MessageOut, status_code=202)
def resend_verification(
    body: EmailIn,
    request: Request,
    background: BackgroundTasks,
    db: DbSession,
    settings: AppSettings,
) -> MessageOut:
    outcome = service.resend_verification(db, settings, email=body.email, ip=client_ip(request))
    _send_after_response(background, outcome)
    return MessageOut(message=CHECK_EMAIL)


@auth_router.post("/login", response_model=SessionStateOut)
def login(
    body: LoginIn, request: Request, response: Response, db: DbSession, settings: AppSettings
) -> SessionStateOut:
    outcome = service.login(
        db,
        settings,
        email=body.email,
        password=body.password,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return _session_response(response, settings, outcome)


@auth_router.post("/logout", response_model=MessageOut)
def logout(
    request: Request, response: Response, db: DbSession, settings: AppSettings
) -> MessageOut:
    ctx = optional_auth(request, db, settings)
    if ctx is not None:
        service.revoke_session(db, ctx.session, "logout")
        db.commit()
    clear_session_cookies(response, settings)
    return MessageOut(message="Signed out.")


@auth_router.post("/password/forgot", response_model=MessageOut, status_code=202)
def forgot_password(
    body: EmailIn,
    request: Request,
    background: BackgroundTasks,
    db: DbSession,
    settings: AppSettings,
) -> MessageOut:
    outcome = service.forgot_password(db, settings, email=body.email, ip=client_ip(request))
    _send_after_response(background, outcome)
    return MessageOut(message=CHECK_EMAIL)


@auth_router.post("/password/reset", response_model=SessionStateOut)
def reset_password(
    body: ResetIn, request: Request, response: Response, db: DbSession, settings: AppSettings
) -> SessionStateOut:
    outcome = service.reset_password(
        db,
        settings,
        token=body.token,
        password=body.password,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return _session_response(response, settings, outcome)


@auth_router.get("/google/start", include_in_schema=False)
def google_start() -> None:
    # Requires a Google OAuth client the developer creates (decision 0008). Until configured,
    # say so honestly rather than presenting a broken button.
    raise AppError(
        503, "feature_unavailable", "Google sign-in isn't set up yet. Use email for now."
    )


# --- Account -----------------------------------------------------------------------------------


@account_router.get("/me", response_model=UserOut)
def me(ctx: CurrentAuth) -> UserOut:
    return user_out(ctx.user)


@account_router.patch("/me", response_model=UserOut)
def update_me(body: ProfilePatchIn, ctx: CurrentAuth, db: DbSession) -> UserOut:
    if body.display_name is not None:
        ctx.user.display_name = body.display_name.strip() or None
    db.commit()
    return user_out(ctx.user)


@account_router.get("/sessions", response_model=list[SessionOut])
def sessions(ctx: CurrentAuth, db: DbSession) -> list[SessionOut]:
    return [
        SessionOut(
            id=s.id,
            device=_describe_device(s.user_agent),
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            current=s.id == ctx.session.id,
        )
        for s in service.list_sessions(db, ctx.user.id)
    ]


@account_router.delete("/sessions/{session_id}", response_model=MessageOut)
def revoke(session_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> MessageOut:
    target = next((s for s in service.list_sessions(db, ctx.user.id) if s.id == session_id), None)
    if target is None:  # Not found and not-yours look identical.
        raise AppError(404, "not_found", "Session not found.")
    service.revoke_session(db, target, "user_revoked")
    db.commit()
    return MessageOut(message="Signed out of that device.")


@account_router.post("/sessions/revoke-others", response_model=MessageOut)
def revoke_others(ctx: CurrentAuth, db: DbSession) -> MessageOut:
    n = service.revoke_all_sessions(
        db, ctx.user.id, except_id=ctx.session.id, reason="user_revoked_others"
    )
    db.commit()
    return MessageOut(message=f"Signed out of {n} other device{'s' if n != 1 else ''}.")


@account_router.post("/reauth", response_model=MessageOut)
def reauth(body: PasswordIn, ctx: CurrentAuth, db: DbSession, settings: AppSettings) -> MessageOut:
    service.reauthenticate(db, settings, ctx.session, ctx.user, body.password)
    return MessageOut(message="Confirmed.")


@account_router.post("/password", response_model=MessageOut)
def change_password(
    body: ChangePasswordIn, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> MessageOut:
    service.change_password(
        db,
        settings,
        session=ctx.session,
        user=ctx.user,
        current=body.current_password,
        new=body.new_password,
    )
    return MessageOut(message="Password changed. Other devices were signed out.")


def _describe_device(user_agent: str | None) -> str:
    ua = (user_agent or "").lower()
    browser = next(
        (
            name
            for key, name in (
                ("edg/", "Edge"),
                ("firefox", "Firefox"),
                ("chrome", "Chrome"),
                ("safari", "Safari"),
            )
            if key in ua
        ),
        "Browser",
    )
    system = next(
        (
            name
            for key, name in (
                ("android", "Android"),
                ("windows", "Windows"),
                ("iphone", "iPhone"),
                ("mac os", "macOS"),
                ("linux", "Linux"),
            )
            if key in ua
        ),
        "unknown device",
    )
    return f"{browser} on {system}"
