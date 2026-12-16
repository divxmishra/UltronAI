"""Admin Console (CLAUDE.md §16, §17).

* Least privilege: every endpoint needs a named permission; the `admin` role alone grants
  nothing. Grants are made with the local CLI (`python -m app.domains.admin.cli`), never by
  sign-up or from the web.
* State-changing actions need a recent password confirmation and are written to an
  append-only, hash-chained audit log.
* Admins see account metadata and counts only. No resumes, transcripts, documents, answers or
  practice text are exposed by any endpoint here, and there is no impersonation.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.jobs import BackgroundJob, JobState
from app.domains.admin.models import (
    AdminAuditEvent,
    AdminGrant,
    FeedbackIssue,
    IssueStatus,
    Permission,
)
from app.domains.auth.models import SecurityEvent, User, UserRole, UserSession, UserStatus
from app.domains.auth.service import record_event, revoke_all_sessions
from app.domains.career.models import JobSource, SourceState
from app.domains.interview.models import InterviewSession
from app.domains.learning.models import LearningDocument
from app.domains.resume.models import Resume
from app.providers import guard
from app.providers.registry import default_registry

GENESIS = "0" * 64
PAGE = 50
STARTED_AT = datetime.now(UTC)


def _now() -> datetime:
    return datetime.now(UTC)


# ── permissions ──────────────────────────────────────────────────────────────────────────


def permissions_of(db: Session, user: User) -> set[str]:
    if user.role != UserRole.ADMIN:
        return set()
    return set(db.scalars(select(AdminGrant.permission).where(AdminGrant.user_id == user.id)))


def grant(db: Session, user: User, perms: list[str], *, by: str) -> list[str]:
    valid = {p.value for p in Permission}
    bad = [p for p in perms if p not in valid]
    if bad:
        raise ValueError(f"Unknown permission(s): {', '.join(bad)}")
    have = permissions_of(db, user) if user.role == UserRole.ADMIN else set()
    user.role = UserRole.ADMIN
    added = [p for p in perms if p not in have]
    for p in added:
        db.add(AdminGrant(user_id=user.id, permission=p, granted_by=by))
    audit(db, by, "admin.grant", "user", str(user.id), {"permissions": sorted(added)})
    return added


def revoke(db: Session, user: User, perms: list[str] | None, *, by: str) -> None:
    q = select(AdminGrant).where(AdminGrant.user_id == user.id)
    if perms:
        q = q.where(AdminGrant.permission.in_(perms))
    for g in db.scalars(q):
        db.delete(g)
    db.flush()
    if not permissions_of(db, user):
        user.role = UserRole.USER
    audit(db, by, "admin.revoke", "user", str(user.id), {"permissions": sorted(perms or ["*"])})


# ── audit log (hash chain) ─────────────────────────────────────────────────────────────


def _digest(
    prev: str,
    seq: int,
    actor: str,
    action: str,
    tt: str | None,
    tid: str | None,
    details: dict[str, Any],
    at: datetime,
) -> str:
    body = json.dumps(
        [prev, seq, actor, action, tt, tid, details, at.isoformat()], sort_keys=True, default=str
    )
    return hashlib.sha256(body.encode()).hexdigest()


def audit(
    db: Session,
    actor: str,
    action: str,
    target_type: str | None,
    target_id: str | None,
    details: dict[str, Any] | None = None,
) -> AdminAuditEvent:
    # Serialise writers so the chain has no forks.
    db.execute(text("SELECT pg_advisory_xact_lock(7243001)"))
    last = db.scalars(select(AdminAuditEvent).order_by(AdminAuditEvent.seq.desc()).limit(1)).first()
    seq = (last.seq + 1) if last else 1
    prev = last.hash if last else GENESIS
    at = _now().replace(microsecond=0)
    d = details or {}
    ev = AdminAuditEvent(
        seq=seq,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=d,
        created_at=at,
        prev_hash=prev,
        hash=_digest(prev, seq, actor, action, target_type, target_id, d, at),
    )
    db.add(ev)
    db.flush()
    return ev


def verify_chain(db: Session) -> dict[str, Any]:
    """Recompute the chain. Rows older than the retention window may have been purged, so the
    first remaining row's prev_hash is trusted as the anchor."""
    rows = list(db.scalars(select(AdminAuditEvent).order_by(AdminAuditEvent.seq)))
    prev = rows[0].prev_hash if rows else GENESIS
    for r in rows:
        expect = _digest(
            prev, r.seq, r.actor, r.action, r.target_type, r.target_id, r.details, r.created_at
        )
        if r.prev_hash != prev or r.hash != expect:
            return {"ok": False, "broken_at_seq": r.seq, "checked": len(rows)}
        prev = r.hash
    return {"ok": True, "broken_at_seq": None, "checked": len(rows)}


def audit_list(db: Session, action: str | None, target_id: str | None, page: int) -> dict[str, Any]:
    q = select(AdminAuditEvent)
    if action:
        q = q.where(AdminAuditEvent.action == action)
    if target_id:
        q = q.where(AdminAuditEvent.target_id == target_id)
    rows = db.scalars(q.order_by(AdminAuditEvent.seq.desc()).offset(page * PAGE).limit(PAGE)).all()
    return {
        "events": [
            {
                "seq": r.seq,
                "actor": r.actor,
                "action": r.action,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "details": r.details,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
        "integrity": verify_chain(db),
    }


# ── overview ─────────────────────────────────────────────────────────────────────────────


def _count(db: Session, model: Any, *where: Any) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*where)) or 0)


def overview(db: Session) -> dict[str, Any]:
    week = _now() - timedelta(days=7)
    snap = guard.status_snapshot(db)
    return {
        "users": {
            "total": _count(db, User),
            "verified": _count(db, User, User.email_verified_at.is_not(None)),
            "restricted": _count(db, User, User.status == UserStatus.RESTRICTED),
            "signed_in_last_7_days": _count(db, User, User.last_login_at >= week),
        },
        "queue": _queue(db),
        "providers": {
            "registered": len(snap),
            "usable": sum(1 for p in snap if p["usable"]),
            "disabled_by_admin": sum(1 for p in snap if p["admin_disabled"]),
        },
        "sources": {s.value: _count(db, JobSource, JobSource.state == s) for s in SourceState},
        "feedback_open": _count(
            db, FeedbackIssue, FeedbackIssue.status.in_([IssueStatus.OPEN, IssueStatus.IN_PROGRESS])
        ),
    }


# ── users ────────────────────────────────────────────────────────────────────────────────


def _user_row(db: Session, u: User) -> dict[str, Any]:
    at = _now()
    return {
        "id": str(u.id),
        "email": u.email,
        "display_name": u.display_name,
        "verified": u.email_verified_at is not None,
        "status": u.status,
        "role": u.role,
        "created_at": u.created_at.isoformat(),
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "active_sessions": _count(
            db,
            UserSession,
            UserSession.user_id == u.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > at,
        ),
    }


def list_users(db: Session, q: str | None, status: str | None, page: int) -> dict[str, Any]:
    stmt = select(User)
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q.strip().lower()}%"))
    if status:
        stmt = stmt.where(User.status == status)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(stmt.order_by(User.created_at.desc()).offset(page * PAGE).limit(PAGE)).all()
    return {
        "total": total,
        "page": page,
        "page_size": PAGE,
        "users": [_user_row(db, u) for u in rows],
    }


def _user(db: Session, user_id: uuid.UUID) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise AppError(404, "not_found", "That user wasn't found.")
    return u


def user_detail(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    u = _user(db, user_id)
    events = db.scalars(
        select(SecurityEvent)
        .where(SecurityEvent.user_id == u.id)
        .order_by(SecurityEvent.created_at.desc())
        .limit(30)
    ).all()
    return {
        **_user_row(db, u),
        # Counts only: never the content (CLAUDE.md §16).
        "usage": {
            "resumes": _count(db, Resume, Resume.user_id == u.id),
            "interviews": _count(db, InterviewSession, InterviewSession.user_id == u.id),
            "learning_documents": _count(db, LearningDocument, LearningDocument.user_id == u.id),
        },
        "security_events": [{"type": e.event_type, "at": e.created_at.isoformat()} for e in events],
        "admin_actions": audit_list(db, None, str(u.id), 0)["events"][:20],
    }


def set_restriction(
    db: Session, actor: User, user_id: uuid.UUID, restrict: bool, reason: str
) -> dict[str, Any]:
    u = _user(db, user_id)
    if u.id == actor.id:
        raise AppError(409, "self_action", "You can't change your own account here.")
    if u.role == UserRole.ADMIN:
        raise AppError(
            409, "admin_target", "Administrator accounts are changed with the local admin tool."
        )
    new = UserStatus.RESTRICTED if restrict else UserStatus.ACTIVE
    if u.status == new:
        raise AppError(409, "no_change", "The account already has that status.")
    u.status = new
    if restrict:
        revoke_all_sessions(db, u.id, reason="admin_restriction")
    record_event(db, "account_restricted" if restrict else "account_unrestricted", user_id=u.id)
    audit(
        db,
        str(actor.id),
        "user.restrict" if restrict else "user.unrestrict",
        "user",
        str(u.id),
        {"reason": reason},
    )
    db.commit()
    return user_detail(db, u.id)


# ── providers ────────────────────────────────────────────────────────────────────────────


def providers(db: Session) -> list[dict[str, Any]]:
    reg = default_registry()
    out = []
    for row in guard.status_snapshot(db, reg):
        e = reg.get(str(row["id"]))
        ctl = db.get(guard.ProviderControl, row["id"])
        out.append(
            {
                **row,
                "cost": e.cost.value if e else None,
                "privacy_passed": e.privacy.passed if e else None,
                "runs_in_browser": e.runs_in_browser if e else None,
                "decision_record": e.decision_record if e else None,
                "evidence_date": e.evidence_date.isoformat() if e else None,
                "models": list(e.models) if e else [],
                "control_reason": ctl.reason if ctl else None,
            }
        )
    return out


def set_provider(
    db: Session, actor: User, provider_id: str, disabled: bool, reason: str
) -> list[dict[str, Any]]:
    if default_registry().get(provider_id) is None:
        raise AppError(404, "not_found", "That provider isn't registered.")
    ctl = db.get(guard.ProviderControl, provider_id)
    if ctl is None:
        ctl = guard.ProviderControl(provider_id=provider_id)
        db.add(ctl)
    ctl.disabled = disabled
    ctl.reason = reason
    ctl.updated_by = str(actor.id)
    ctl.updated_at = _now()
    audit(
        db,
        str(actor.id),
        "provider.disable" if disabled else "provider.enable",
        "provider",
        provider_id,
        {"reason": reason},
    )
    db.commit()
    return providers(db)


# ── job sources ──────────────────────────────────────────────────────────────────────────


def sources(db: Session) -> list[dict[str, Any]]:
    return [
        {
            "id": str(s.id),
            "key": s.key,
            "name": s.name,
            "domain": s.domain,
            "method": s.method,
            "state": s.state,
            "health": s.health,
            "refresh_hours": s.refresh_hours,
            "rate_limit_per_hour": s.rate_limit_per_hour,
            "permission_evidence": s.permission_evidence,
            "evidence_checked_on": s.evidence_checked_on,
            "decision_record": s.decision_record,
            "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None,
            "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
            "consecutive_failures": s.consecutive_failures,
        }
        for s in db.scalars(select(JobSource).order_by(JobSource.name))
    ]


def set_source(
    db: Session, actor: User, source_id: uuid.UUID, action: str, reason: str
) -> list[dict[str, Any]]:
    s = db.get(JobSource, source_id)
    if s is None:
        raise AppError(404, "not_found", "That source wasn't found.")
    before = s.state
    if action == "pause":
        if s.state != SourceState.APPROVED:
            raise AppError(409, "invalid_state", "Only an approved source can be paused.")
        s.state = SourceState.PAUSED
    elif action == "resume":
        if s.state != SourceState.PAUSED:
            raise AppError(409, "invalid_state", "Only a paused source can be resumed.")
        if not (s.permission_evidence and s.decision_record):
            raise AppError(409, "no_evidence", "This source has no recorded permission evidence.")
        s.state = SourceState.APPROVED
    else:  # disable: the kill switch. Re-approval is a developer decision, not a console action.
        s.state = SourceState.DISABLED
    audit(
        db,
        str(actor.id),
        f"source.{action}",
        "source",
        str(s.id),
        {"reason": reason, "from": before, "to": s.state},
    )
    db.commit()
    return sources(db)


# ── security and system ──────────────────────────────────────────────────────────────────


def security_events(db: Session, event_type: str | None, page: int) -> list[dict[str, Any]]:
    q = select(SecurityEvent)
    if event_type:
        q = q.where(SecurityEvent.event_type == event_type)
    rows = db.scalars(
        q.order_by(SecurityEvent.created_at.desc()).offset(page * PAGE).limit(PAGE)
    ).all()
    return [
        {
            "type": e.event_type,
            "user_id": str(e.user_id) if e.user_id else None,
            "at": e.created_at.isoformat(),
            # Details are already minimised at write time (hashes, reasons; no secrets).
            "details": e.details,
        }
        for e in rows
    ]


def _queue(db: Session) -> dict[str, int]:
    rows = db.execute(select(BackgroundJob.state, func.count()).group_by(BackgroundJob.state)).all()
    out = {s.value: 0 for s in JobState}
    out.update({str(k): int(v) for k, v in rows})
    return out


def _dir_bytes(path: os.PathLike[str] | str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                continue
    return total


def _memory() -> dict[str, int] | None:
    """Linux only (/proc). Elsewhere memory is reported as not measured, not guessed."""
    try:
        with open("/proc/meminfo", encoding="ascii") as fh:
            info = {line.split(":")[0]: int(line.split()[1]) * 1024 for line in fh if line.split()}
        return {"total_bytes": info["MemTotal"], "available_bytes": info["MemAvailable"]}
    except (OSError, KeyError, ValueError, IndexError):
        return None


def system(db: Session, settings: Settings) -> dict[str, Any]:
    db_bytes = db.scalar(text("SELECT pg_database_size(current_database())"))
    storage = settings.storage_dir
    probe = storage
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent  # nearest existing folder on the same disk
    disk = shutil.disk_usage(probe)
    dead = db.scalars(
        select(BackgroundJob)
        .where(BackgroundJob.state == JobState.DEAD)
        .order_by(BackgroundJob.created_at.desc())
        .limit(20)
    ).all()
    load = os.getloadavg() if hasattr(os, "getloadavg") else None
    return {
        "app": {"started_at": STARTED_AT.isoformat(), "environment": settings.environment.value},
        "database": {"ok": True, "size_bytes": int(db_bytes or 0)},
        "queue": _queue(db),
        "dead_jobs": [
            {
                "id": str(j.id),
                "kind": j.kind,
                "attempts": j.attempts,
                "created_at": j.created_at.isoformat(),
                "error_category": j.error_category,
            }
            for j in dead
        ],
        "storage": {"bytes": _dir_bytes(storage) if storage.exists() else 0},
        "disk": {"total_bytes": disk.total, "free_bytes": disk.free},
        "memory": _memory(),
        "load_average": list(load) if load else None,
        "backups": {"configured": False, "note": "Backups are set up in Phase 5."},
        "tls": {"note": "TLS is handled by the reverse proxy in deployment; not measured locally."},
    }


# ── feedback ─────────────────────────────────────────────────────────────────────────────

CATEGORIES = ("bug", "idea", "content", "account", "other")


def _issue_out(i: FeedbackIssue, *, admin: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(i.id),
        "category": i.category,
        "message": i.message,
        "status": i.status,
        "created_at": i.created_at.isoformat(),
        "updated_at": i.updated_at.isoformat(),
    }
    if admin:
        out["user_id"] = str(i.user_id)
        out["diagnostics"] = i.diagnostics
        out["admin_note"] = i.admin_note
    return out


def submit_feedback(
    db: Session, user_id: uuid.UUID, category: str, message: str, diagnostics: dict[str, Any]
) -> dict[str, Any]:
    recent = _count(
        db,
        FeedbackIssue,
        FeedbackIssue.user_id == user_id,
        FeedbackIssue.created_at >= _now() - timedelta(days=1),
    )
    if recent >= 10:
        raise AppError(
            429, "rate_limited", "You've sent a lot of feedback today. Please try again tomorrow."
        )
    i = FeedbackIssue(
        user_id=user_id, category=category, message=message.strip(), diagnostics=diagnostics
    )
    db.add(i)
    db.commit()
    return _issue_out(i, admin=False)


def my_feedback(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(FeedbackIssue)
        .where(FeedbackIssue.user_id == user_id)
        .order_by(FeedbackIssue.created_at.desc())
        .limit(50)
    )
    return [_issue_out(i, admin=False) for i in rows]


def list_feedback(db: Session, status: str | None, page: int) -> list[dict[str, Any]]:
    q = select(FeedbackIssue)
    if status:
        q = q.where(FeedbackIssue.status == status)
    rows = db.scalars(q.order_by(FeedbackIssue.created_at.desc()).offset(page * PAGE).limit(PAGE))
    return [_issue_out(i, admin=True) for i in rows]


def update_feedback(
    db: Session, actor: User, issue_id: uuid.UUID, status: str, note: str | None
) -> dict[str, Any]:
    i = db.get(FeedbackIssue, issue_id)
    if i is None:
        raise AppError(404, "not_found", "That issue wasn't found.")
    i.status = status
    if note is not None:
        i.admin_note = note.strip() or None
    audit(db, str(actor.id), "feedback.update", "feedback", str(i.id), {"status": status})
    db.commit()
    return _issue_out(i, admin=True)


def revoke_sessions(db: Session, user: User | None, *, by: str, reason: str) -> int:
    """Incident response: end every active session of one account, or of all accounts."""
    from app.domains.auth.models import UserSession

    q = update(UserSession).where(UserSession.revoked_at.is_(None))
    if user is not None:
        q = q.where(UserSession.user_id == user.id)
    n = int(db.execute(q.values(revoked_at=datetime.now(UTC))).rowcount or 0)  # type: ignore[attr-defined]
    audit(
        db,
        by,
        "sessions.revoke",
        "user" if user else "all_users",
        str(user.id) if user else None,
        {"reason": reason[:300], "count": n},
    )
    db.commit()
    return n
