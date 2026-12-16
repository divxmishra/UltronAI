"""Data rights and retention (CLAUDE.md §16).

- Export: a background job builds a ZIP (see ``export.py``); it expires after
  ``ULTRON_EXPORT_TTL_HOURS`` and is then deleted.
- Account deletion: password-confirmed, immediate in the primary system, recorded in the
  deletion ledger; copies inside backups expire with the backup retention window.
- Retention: optional per-user auto-delete for interviews and practice; the inactive-account
  baseline (notice, then deletion); housekeeping for expired tokens, sessions, logs, exports
  and orphaned files.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core import jobs
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.storage import get_storage
from app.domains.privacy import export as export_builder
from app.domains.privacy import ledger
from app.domains.privacy.models import (
    ExportRequest,
    ExportStatus,
    LedgerKind,
    RetentionSetting,
)

log = get_logger(__name__)

RETENTION_CHOICES = (None, 30, 90, 180, 365)
EXPORTS_PER_DAY = 3
LOG_RETENTION_DAYS = 90  # email delivery and provider usage records
FINISHED_JOB_DAYS = 30
ORPHAN_GRACE = timedelta(days=1)  # uploads write the file before the row commits
NOTICE_LEAD_DAYS = 30


def _now() -> datetime:
    return datetime.now(UTC)


# ── retention settings ───────────────────────────────────────────────────────────────────


def retention_get(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    row = db.get(RetentionSetting, user_id)
    return {
        "interviews_days": row.interviews_days if row else None,
        "practice_days": row.practice_days if row else None,
        "choices": list(RETENTION_CHOICES),
    }


def retention_set(
    db: Session, user_id: uuid.UUID, interviews_days: int | None, practice_days: int | None
) -> dict[str, Any]:
    for v in (interviews_days, practice_days):
        if v not in RETENTION_CHOICES:
            raise AppError(422, "invalid_choice", "Choose one of the listed periods.")
    row = db.get(RetentionSetting, user_id)
    if row is None:
        row = RetentionSetting(user_id=user_id)
        db.add(row)
    row.interviews_days = interviews_days
    row.practice_days = practice_days
    row.updated_at = _now()
    db.commit()
    return retention_get(db, user_id)


# ── export ───────────────────────────────────────────────────────────────────────────────


def _export_out(r: ExportRequest) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "status": r.status,
        "created_at": r.created_at.isoformat(),
        "ready_at": r.ready_at.isoformat() if r.ready_at else None,
        "expires_at": r.expires_at.isoformat() if r.expires_at else None,
        "size_bytes": r.size_bytes,
        "downloaded": r.downloaded_at is not None,
    }


def request_export(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    pending = db.scalar(
        select(ExportRequest).where(
            ExportRequest.user_id == user_id, ExportRequest.status == ExportStatus.PENDING
        )
    )
    if pending is not None:
        return _export_out(pending)
    recent = db.scalar(
        select(func.count())
        .select_from(ExportRequest)
        .where(
            ExportRequest.user_id == user_id,
            ExportRequest.created_at > _now() - timedelta(days=1),
        )
    )
    if (recent or 0) >= EXPORTS_PER_DAY:
        raise AppError(429, "rate_limited", "You can request 3 exports a day. Try again tomorrow.")
    req = ExportRequest(user_id=user_id)
    db.add(req)
    db.flush()
    jobs.enqueue(
        db,
        "privacy.export",
        {"export_id": str(req.id)},
        user_id=user_id,
        key=f"export:{req.id}",
    )
    db.commit()
    return _export_out(req)


def list_exports(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(ExportRequest)
        .where(ExportRequest.user_id == user_id)
        .order_by(ExportRequest.created_at.desc())
        .limit(10)
    ).all()
    return [_export_out(r) for r in rows]


def download_export(db: Session, user_id: uuid.UUID, export_id: uuid.UUID) -> tuple[bytes, str]:
    r = db.get(ExportRequest, export_id)
    if r is None or r.user_id != user_id:
        raise AppError(404, "not_found", "That export doesn't exist.")
    if r.status != ExportStatus.READY or not r.storage_key:
        raise AppError(409, "not_ready", "This export isn't available to download.")
    if r.expires_at and r.expires_at < _now():
        raise AppError(409, "not_ready", "This export has expired. Request a new one.")
    data = get_storage(get_settings().storage_dir).get(r.storage_key)
    r.downloaded_at = _now()
    db.commit()
    stamp = (r.ready_at or r.created_at).strftime("%Y%m%d")
    return data, f"ultron-export-{stamp}.zip"


@jobs.handler("privacy.export")
def run_export(db: Session, job: jobs.BackgroundJob) -> None:
    req = db.get(ExportRequest, uuid.UUID(job.payload["export_id"]))
    if req is None or req.status != ExportStatus.PENDING:
        return  # deleted with the account, or already done (idempotent)
    settings = get_settings()
    try:
        data = export_builder.build(db, settings, req.user_id)
    except Exception as exc:
        req.status = ExportStatus.FAILED
        req.error_category = type(exc).__name__[:64]
        db.commit()
        raise jobs.PermanentError("export_failed") from exc
    key = get_storage(settings.storage_dir).put("exports", data)
    req.storage_key = key
    req.size_bytes = len(data)
    req.status = ExportStatus.READY
    req.ready_at = _now()
    req.expires_at = req.ready_at + timedelta(hours=settings.export_ttl_hours)
    db.commit()


# ── account deletion ─────────────────────────────────────────────────────────────────────


def _user_file_keys(db: Session, user_id: uuid.UUID) -> list[str]:
    from app.domains.learning.models import LearningDocument
    from app.domains.resume.models import ResumeVersion

    keys: list[str | None] = []
    keys += db.scalars(
        select(ResumeVersion.storage_key).where(ResumeVersion.user_id == user_id)
    ).all()
    keys += db.scalars(
        select(LearningDocument.storage_key).where(LearningDocument.user_id == user_id)
    ).all()
    keys += db.scalars(
        select(ExportRequest.storage_key).where(ExportRequest.user_id == user_id)
    ).all()
    return [k for k in keys if k]


def purge_user(db: Session, settings: Settings, user_id: uuid.UUID) -> bool:
    """Remove a user and everything that belongs to them from the primary system.

    Database rows go through ``ON DELETE CASCADE`` from ``users``; records kept for security
    or operations lose their link to the person (``SET NULL``) or are deleted here. Files are
    deleted after the commit; anything missed is caught by the orphan sweep.
    Returns False if the user no longer exists.
    """
    from app.domains.auth.models import User
    from app.providers.guard import ProviderUsage

    if db.get(User, user_id) is None:
        return False
    keys = _user_file_keys(db, user_id)
    db.execute(delete(jobs.BackgroundJob).where(jobs.BackgroundJob.user_id == user_id))
    db.execute(update(ProviderUsage).where(ProviderUsage.user_id == user_id).values(user_id=None))
    db.execute(delete(User).where(User.id == user_id))
    db.commit()
    storage = get_storage(settings.storage_dir)
    for key in keys:
        try:
            storage.delete(key)
        except (OSError, ValueError):
            log.warning("purge: file left for the orphan sweep")
    return True


def delete_account(db: Session, settings: Settings, user_id: uuid.UUID, *, reason: str) -> None:
    """Ledger first (same transaction as nothing else), then purge, then file the ledger."""
    ledger.record(db, settings, LedgerKind.USER, user_id, user_id, reason=reason)
    db.commit()
    purge_user(db, settings, user_id)
    ledger.file_pending(db, settings)


# ── maintenance (daily) ──────────────────────────────────────────────────────────────────


def _expire_exports(db: Session, settings: Settings, at: datetime) -> int:
    rows = db.scalars(
        select(ExportRequest).where(
            ExportRequest.status == ExportStatus.READY, ExportRequest.expires_at < at
        )
    ).all()
    storage = get_storage(settings.storage_dir)
    for r in rows:
        if r.storage_key:
            storage.delete(r.storage_key)
        r.storage_key = None
        r.status = ExportStatus.EXPIRED
    db.commit()
    return len(rows)


def _apply_retention(db: Session, settings: Settings, at: datetime) -> dict[str, int]:
    from app.domains.coaching import service as coaching
    from app.domains.coaching.models import PracticeAttempt
    from app.domains.interview import service as interview
    from app.domains.interview.models import InterviewSession, SessionState

    finished = (SessionState.COMPLETED, SessionState.ABANDONED, SessionState.EXPIRED)
    out = {"interviews": 0, "practice": 0}
    for s in db.scalars(select(RetentionSetting)).all():
        if s.interviews_days:
            cutoff = at - timedelta(days=s.interviews_days)
            ids = db.scalars(
                select(InterviewSession.id).where(
                    InterviewSession.user_id == s.user_id,
                    InterviewSession.created_at < cutoff,
                    InterviewSession.state.in_(finished),
                )
            ).all()
            for sid in ids:
                ledger.record(
                    db, settings, LedgerKind.INTERVIEW_SESSION, s.user_id, sid, reason="retention"
                )
                interview.delete_session(db, s.user_id, sid)
                out["interviews"] += 1
        if s.practice_days:
            cutoff = at - timedelta(days=s.practice_days)
            ids = db.scalars(
                select(PracticeAttempt.id).where(
                    PracticeAttempt.user_id == s.user_id, PracticeAttempt.created_at < cutoff
                )
            ).all()
            for pid in ids:
                ledger.record(
                    db, settings, LedgerKind.PRACTICE_ATTEMPT, s.user_id, pid, reason="retention"
                )
                coaching.delete_attempt(db, s.user_id, pid)
                out["practice"] += 1
    return out


def _last_activity(db: Session) -> list[tuple[Any, datetime]]:
    from app.domains.auth.models import User, UserSession

    seen = (
        select(UserSession.user_id, func.max(UserSession.last_seen_at).label("seen"))
        .group_by(UserSession.user_id)
        .subquery()
    )
    rows = db.execute(select(User, seen.c.seen).outerjoin(seen, seen.c.user_id == User.id)).all()
    out = []
    for user, s in rows:
        latest = max(d for d in (user.created_at, user.last_login_at, s) if d is not None)
        out.append((user, latest))
    return out


def _inactive_accounts(db: Session, settings: Settings, at: datetime) -> dict[str, int]:
    """Notice 30 days before the inactivity limit; delete only after a notice was sent and
    the account stayed inactive. Admin accounts are never auto-deleted."""
    from app.domains.auth.models import UserRole
    from app.domains.auth.service import send_inactivity_notice

    limit = timedelta(days=round(settings.inactive_account_months * 30.44))
    notice_at = limit - timedelta(days=NOTICE_LEAD_DAYS)
    out = {"notified": 0, "deleted": 0}
    for user, latest in _last_activity(db):
        if user.role == UserRole.ADMIN:
            continue
        idle = at - latest
        if user.inactivity_notice_at is None:
            if idle >= notice_at:
                send_inactivity_notice(db, settings, user, deletion_on=latest + limit)
                out["notified"] += 1
        elif idle >= limit and at - user.inactivity_notice_at >= timedelta(days=NOTICE_LEAD_DAYS):
            delete_account(db, settings, user.id, reason="inactivity")
            out["deleted"] += 1
    return out


def _housekeeping(db: Session, settings: Settings, at: datetime) -> dict[str, int]:
    from app.domains.admin.models import AdminAuditEvent
    from app.domains.auth.models import OneTimeToken, RateLimitBucket, SecurityEvent, UserSession
    from app.domains.email.models import EmailDelivery
    from app.providers.guard import ProviderUsage

    def gone(stmt: Any) -> int:
        return int(db.execute(stmt).rowcount or 0)  # type: ignore[attr-defined]

    logs = at - timedelta(days=LOG_RETENTION_DAYS)
    audit = at - timedelta(days=settings.audit_retention_days)
    out = {
        "tokens": gone(
            delete(OneTimeToken).where(OneTimeToken.expires_at < at - timedelta(days=1))
        ),
        "sessions": gone(
            delete(UserSession).where(UserSession.expires_at < at - timedelta(days=30))
        ),
        "rate_limits": gone(
            delete(RateLimitBucket).where(RateLimitBucket.window_start < at - timedelta(days=2))
        ),
        "security_events": gone(delete(SecurityEvent).where(SecurityEvent.created_at < audit)),
        "email_records": gone(delete(EmailDelivery).where(EmailDelivery.created_at < logs)),
        "provider_usage": gone(delete(ProviderUsage).where(ProviderUsage.created_at < logs)),
        "finished_jobs": gone(
            delete(jobs.BackgroundJob).where(
                jobs.BackgroundJob.state.in_((jobs.JobState.SUCCEEDED, jobs.JobState.CANCELLED)),
                jobs.BackgroundJob.updated_at < at - timedelta(days=FINISHED_JOB_DAYS),
            )
        ),
        "audit_events": gone(delete(AdminAuditEvent).where(AdminAuditEvent.created_at < audit)),
    }
    db.commit()
    return out


def _referenced_keys(db: Session) -> set[str]:
    from app.domains.learning.models import LearningDocument
    from app.domains.resume.models import ResumeVersion

    keys: set[str | None] = set()
    keys |= set(db.scalars(select(ResumeVersion.storage_key)).all())
    keys |= set(db.scalars(select(LearningDocument.storage_key)).all())
    keys |= set(db.scalars(select(ExportRequest.storage_key)).all())
    return {k for k in keys if k}


def sweep_orphans(db: Session, settings: Settings, at: datetime) -> int:
    """Delete stored files that no record points to (e.g. a crash between commit and file
    deletion). Only files older than a day are touched, so in-flight uploads are safe."""
    root: Path = settings.storage_dir.resolve()
    if not root.exists():
        return 0
    referenced = _referenced_keys(db)
    storage = get_storage(root)
    removed = 0
    for ns in ("resumes", "documents", "exports"):
        base = root / ns
        if not base.is_dir():
            continue
        for path in base.glob("*/*"):
            if not path.is_file() or path.suffix:
                continue
            key = f"{ns}/{path.parent.name}/{path.name}"
            if key in referenced:
                continue
            modified = datetime.fromtimestamp(path.stat().st_mtime, UTC)
            if at - modified < ORPHAN_GRACE:
                continue
            storage.delete(key)
            removed += 1
    return removed


def run_maintenance(
    db: Session, settings: Settings | None = None, now: datetime | None = None
) -> dict[str, Any]:
    settings = settings or get_settings()
    at = now or _now()
    out: dict[str, Any] = {
        "exports_expired": _expire_exports(db, settings, at),
        "retention": _apply_retention(db, settings, at),
        "inactive_accounts": _inactive_accounts(db, settings, at),
        "housekeeping": _housekeeping(db, settings, at),
        "orphan_files": sweep_orphans(db, settings, at),
    }
    ledger.file_pending(db, settings)
    out["ledger_pruned"] = ledger.prune(db, settings, at)
    log.info("maintenance", extra={"fields": {"result": out}})
    return out


@jobs.handler("privacy.maintenance")
def maintenance_job(db: Session, job: jobs.BackgroundJob) -> None:
    run_maintenance(db)


def schedule_daily(db: Session, now: datetime | None = None) -> None:
    """Enqueue today's maintenance once (idempotency key per UTC day)."""
    day = (now or _now()).strftime("%Y-%m-%d")
    jobs.enqueue(db, "privacy.maintenance", {}, key=f"maintenance:{day}", priority=200)
    db.commit()
