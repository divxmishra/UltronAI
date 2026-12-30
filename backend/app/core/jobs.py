"""PostgreSQL-backed background job queue (CLAUDE.md §18, decision 0008).

- Atomic claim with ``FOR UPDATE SKIP LOCKED`` (safe with several workers).
- Idempotency key: enqueueing the same logical job twice returns the existing job.
- Bounded retries with exponential backoff; then ``dead`` (visible, never retried forever).
- Stale-job recovery: a job locked longer than ``STALE_AFTER`` is requeued.
- Handlers are registered by kind and must be idempotent.
"""

from __future__ import annotations

import socket
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, DateTime, Index, Integer, String, Uuid, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.logging import get_logger
from app.db.base import Base, Timestamps, UUIDPk

log = get_logger(__name__)
JsonType = JSON().with_variant(JSONB(), "postgresql")

STALE_AFTER = timedelta(minutes=10)

# Set whenever this process queues a job, so an in-process worker (app.worker, embedded
# mode) can pick it up at once instead of polling the database. Separate worker processes
# never see it and keep polling as before.
wakeup = threading.Event()
BACKOFF_BASE_SECONDS = 5


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"  # will retry
    DEAD = "dead"  # gave up; visible to admins
    CANCELLED = "cancelled"


class BackgroundJob(UUIDPk, Timestamps, Base):
    __tablename__ = "background_jobs"

    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default=JobState.QUEUED)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(120))
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    error_category: Mapped[str | None] = mapped_column(String(48))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_background_jobs_claim", "state", "run_after", "priority"),)


class RetryableError(Exception):
    def __init__(self, category: str) -> None:
        super().__init__(category)
        self.category = category


class PermanentError(Exception):
    def __init__(self, category: str) -> None:
        super().__init__(category)
        self.category = category


Handler = Callable[[Session, BackgroundJob], None]
_HANDLERS: dict[str, Handler] = {}


def handler(kind: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        _HANDLERS[kind] = fn
        return fn

    return deco


def enqueue(
    db: Session,
    kind: str,
    payload: dict[str, Any],
    *,
    user_id: uuid.UUID | None = None,
    key: str | None = None,
    priority: int = 100,
    max_attempts: int = 3,
) -> BackgroundJob:
    if key:
        existing = db.scalar(select(BackgroundJob).where(BackgroundJob.idempotency_key == key))
        if existing is not None:
            return existing
    job = BackgroundJob(
        kind=kind,
        payload=payload,
        user_id=user_id,
        idempotency_key=key,
        priority=priority,
        max_attempts=max_attempts,
        run_after=datetime.now(UTC),
    )
    db.add(job)
    db.flush()
    wakeup.set()
    return job


def recover_stale(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    rows = db.scalars(
        select(BackgroundJob)
        .where(
            BackgroundJob.state == JobState.RUNNING,
            BackgroundJob.locked_at < now - STALE_AFTER,
        )
        .with_for_update(skip_locked=True)
    ).all()
    for job in rows:
        job.state = JobState.FAILED if job.attempts < job.max_attempts else JobState.DEAD
        job.error_category = "stale"
        job.locked_at = None
        job.locked_by = None
        job.run_after = now
    db.commit()
    return len(rows)


def claim(db: Session, worker: str, kinds: set[str] | None = None) -> BackgroundJob | None:
    now = datetime.now(UTC)
    stmt = (
        select(BackgroundJob)
        .where(
            BackgroundJob.state.in_([JobState.QUEUED, JobState.FAILED]),
            BackgroundJob.run_after <= now,
        )
        .order_by(BackgroundJob.priority, BackgroundJob.run_after)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if kinds:
        stmt = stmt.where(BackgroundJob.kind.in_(kinds))
    job = db.scalar(stmt)
    if job is None:
        db.rollback()
        return None
    job.state = JobState.RUNNING
    job.attempts += 1
    job.locked_at = now
    job.locked_by = worker
    db.commit()
    return job


def run_one(db: Session, worker: str | None = None) -> BackgroundJob | None:
    """Claim and run a single job. Returns the job (in its final state) or None."""
    worker = worker or f"{socket.gethostname()}:{uuid.uuid4().hex[:6]}"
    job = claim(db, worker)
    if job is None:
        return None
    fn = _HANDLERS.get(job.kind)
    try:
        if fn is None:
            raise PermanentError("unknown_kind")
        fn(db, job)
        job.state = JobState.SUCCEEDED
        job.error_category = None
    except PermanentError as exc:
        db.rollback()
        job = db.get(BackgroundJob, job.id) or job
        job.state = JobState.DEAD
        job.error_category = exc.category
    except Exception as exc:  # retry with backoff; never forever
        db.rollback()
        job = db.get(BackgroundJob, job.id) or job
        job.error_category = (
            exc.category if isinstance(exc, RetryableError) else type(exc).__name__[:48]
        )
        if job.attempts >= job.max_attempts:
            job.state = JobState.DEAD
        else:
            job.state = JobState.FAILED
            job.run_after = datetime.now(UTC) + timedelta(
                seconds=BACKOFF_BASE_SECONDS * 4 ** (job.attempts - 1)
            )
        log.warning(
            "background job failed",
            extra={
                "fields": {
                    "job_kind": job.kind,
                    "attempt": job.attempts,
                    "category": job.error_category,
                }
            },
        )
    job.locked_at = None
    job.locked_by = None
    if job.state in (JobState.SUCCEEDED, JobState.DEAD):
        job.finished_at = datetime.now(UTC)
    db.commit()
    return job


def drain(db: Session, limit: int = 50) -> int:
    """Run queued jobs until none are due (tests, local dev)."""
    n = 0
    while n < limit and run_one(db, "drain") is not None:
        n += 1
    return n
