"""Deletion ledger (CLAUDE.md §16, docs/BACKUP_RESTORE.md).

Every user-requested or retention deletion is recorded here with identifiers only. The ledger
lives in two places:

- the ``deletion_ledger`` table (so it travels with the database), and
- an append-only JSON-lines file outside the database (``ULTRON_LEDGER_PATH``), so a deletion
  made *after* a backup was taken is still known when that older backup is restored.

After a restore, ``apply`` merges the file into the table and re-runs every deletion. Replays
are idempotent: a record that is already gone is counted and skipped.

Order matters: a ledger row is added in the same transaction as the deletion (so a failed
deletion leaves no entry), and is appended to the file only after that commit (so the file
never names a deletion that did not happen). ``file_pending`` catches up any row whose file
append was interrupted.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.domains.privacy.models import DeletionLedger, LedgerKind

log = get_logger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def record(
    db: Session,
    settings: Settings,
    kind: LedgerKind,
    owner_id: uuid.UUID,
    subject: str | uuid.UUID,
    *,
    reason: str = "user",
    at: datetime | None = None,
) -> DeletionLedger:
    """Add a ledger row to the current transaction (the caller's commit makes it durable)."""
    when = at or _now()
    row = DeletionLedger(
        kind=str(kind),
        owner_id=owner_id,
        subject=str(subject),
        reason=reason,
        requested_at=when,
        backups_clear_at=when + timedelta(days=settings.backup_retention_days),
    )
    db.add(row)
    return row


def _line(row: DeletionLedger) -> str:
    return json.dumps(
        {
            "id": str(row.id),
            "kind": row.kind,
            "owner_id": str(row.owner_id),
            "subject": row.subject,
            "reason": row.reason,
            "requested_at": row.requested_at.isoformat(),
            "backups_clear_at": row.backups_clear_at.isoformat(),
        },
        separators=(",", ":"),
    )


def file_pending(db: Session, settings: Settings) -> int:
    """Append committed rows that are not yet in the ledger file. Safe to call repeatedly."""
    rows = db.scalars(
        select(DeletionLedger)
        .where(DeletionLedger.filed_at.is_(None))
        .order_by(DeletionLedger.requested_at)
    ).all()
    if not rows:
        return 0
    path = settings.ledger_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(_line(row) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    at = _now()
    for row in rows:
        row.filed_at = at
    db.commit()
    return len(rows)


def read_file(path: Path) -> list[dict[str, Any]]:
    """Entries from a ledger file. A torn last line (crash mid-append) is ignored."""
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            raw = raw.strip()
            if not raw:
                continue
            try:
                entry = json.loads(raw)
                uuid.UUID(entry["id"])
                LedgerKind(entry["kind"])
            except (ValueError, KeyError, TypeError):
                log.warning("ledger: skipped an unreadable line")
                continue
            out.append(entry)
    return out


def merge_file(db: Session, path: Path) -> int:
    """Insert file entries that the (possibly restored) database does not have."""
    known = {str(i) for i in db.scalars(select(DeletionLedger.id)).all()}
    added = 0
    for e in read_file(path):
        if e["id"] in known:
            continue
        db.add(
            DeletionLedger(
                id=uuid.UUID(e["id"]),
                kind=e["kind"],
                owner_id=uuid.UUID(e["owner_id"]),
                subject=e["subject"],
                reason=e.get("reason", "user"),
                requested_at=datetime.fromisoformat(e["requested_at"]),
                backups_clear_at=datetime.fromisoformat(e["backups_clear_at"]),
                filed_at=_now(),
            )
        )
        known.add(e["id"])
        added += 1
    db.commit()
    return added


def _replay(db: Session, settings: Settings, row: DeletionLedger) -> bool:
    """Re-run one deletion. Returns False when the record was already gone."""
    from app.domains.coaching import service as coaching
    from app.domains.interview import service as interview
    from app.domains.learning import service as learning
    from app.domains.learning import study
    from app.domains.learning.models import LearningQuery
    from app.domains.privacy import service as privacy
    from app.domains.profile import service as profile
    from app.domains.resume import service as resume
    from app.domains.roadmap import service as roadmap

    owner = row.owner_id
    kind = LedgerKind(row.kind)
    try:
        if kind is LedgerKind.USER:
            return privacy.purge_user(db, settings, owner)
        if kind is LedgerKind.LEARNING_HISTORY:
            n = db.execute(
                delete(LearningQuery).where(
                    LearningQuery.user_id == owner, LearningQuery.created_at <= row.requested_at
                )
            ).rowcount  # type: ignore[attr-defined]
            db.commit()
            return bool(n)
        if kind is LedgerKind.PROFILE_FACT:
            fact_kind, _, fact_id = row.subject.partition(":")
            profile.delete_fact(db, profile.kind(fact_kind), owner, uuid.UUID(fact_id))
            return True
        sid = uuid.UUID(row.subject)
        if kind is LedgerKind.RESUME:
            resume.delete_resume(db, settings, owner, sid)
        elif kind is LedgerKind.LEARNING_DOCUMENT:
            learning.delete_document(db, owner, sid)
        elif kind is LedgerKind.LEARNING_QUIZ:
            study.delete_quiz(db, owner, sid)
        elif kind is LedgerKind.PROVIDER_KEY:
            from app.providers import byok

            return byok.delete_by_id(db, owner, sid)
        elif kind is LedgerKind.INTERVIEW_SESSION:
            interview.delete_session(db, owner, sid)
        elif kind is LedgerKind.PRACTICE_ATTEMPT:
            coaching.delete_attempt(db, owner, sid)
        elif kind is LedgerKind.ROADMAP:
            roadmap.delete(db, owner, sid)
        elif kind is LedgerKind.CAREER_GOAL:
            profile.delete_goal(db, owner, sid)
        return True
    except AppError as exc:
        db.rollback()
        if exc.status_code == 404:
            return False
        raise


def apply(db: Session, settings: Settings, extra_files: list[Path] | None = None) -> dict[str, int]:
    """Merge ledger files into the table, then replay every entry (oldest first)."""
    merged = merge_file(db, settings.ledger_path)
    for path in extra_files or []:
        merged += merge_file(db, path)
    rows = db.scalars(select(DeletionLedger).order_by(DeletionLedger.requested_at)).all()
    applied = gone = failed = 0
    for row in rows:
        try:
            if _replay(db, settings, row):
                applied += 1
            else:
                gone += 1
        except Exception:
            db.rollback()
            failed += 1
            log.exception("ledger: replay failed", extra={"fields": {"entry": str(row.id)}})
    file_pending(db, settings)
    return {
        "entries": len(rows),
        "merged": merged,
        "applied": applied,
        "gone": gone,
        "failed": failed,
    }


def prune(db: Session, settings: Settings, now: datetime | None = None) -> int:
    """Drop entries whose every possibly-affected backup has expired; rewrite the file."""
    at = now or _now()
    file_pending(db, settings)
    expired = db.scalars(
        select(DeletionLedger.id).where(DeletionLedger.backups_clear_at < at)
    ).all()
    if expired:
        db.execute(delete(DeletionLedger).where(DeletionLedger.id.in_(expired)))
        db.commit()
    path = settings.ledger_path
    if path.exists():
        keep = [e for e in read_file(path) if datetime.fromisoformat(e["backups_clear_at"]) >= at]
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            for e in keep:
                fh.write(json.dumps(e, separators=(",", ":")) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    return len(expired)


def status(db: Session, owner_id: uuid.UUID) -> dict[str, Any]:
    """What the user can see about their own deletions."""
    rows = db.scalars(
        select(DeletionLedger)
        .where(DeletionLedger.owner_id == owner_id)
        .order_by(DeletionLedger.requested_at.desc())
    ).all()
    pending = [r for r in rows if r.backups_clear_at > _now()]
    return {
        "deleted_items": len(rows),
        "backup_copies_pending": len(pending),
        "backups_clear_by": max((r.backups_clear_at for r in pending), default=None),
    }
