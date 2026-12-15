"""PostgreSQL job queue: idempotency, bounded retries, dead-letter, stale recovery."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.core import jobs
from app.db.session import new_session

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]

CALLS: list[str] = []


@jobs.handler("test.ok")
def _ok(db: Session, job: jobs.BackgroundJob) -> None:
    CALLS.append(job.payload["v"])


@jobs.handler("test.flaky")
def _flaky(db: Session, job: jobs.BackgroundJob) -> None:
    raise jobs.RetryableError("upstream")


@jobs.handler("test.bad")
def _bad(db: Session, job: jobs.BackgroundJob) -> None:
    raise jobs.PermanentError("invalid_input")


def test_idempotent_enqueue_and_run() -> None:
    CALLS.clear()
    with new_session() as db:
        a = jobs.enqueue(db, "test.ok", {"v": "1"}, key="k1")
        b = jobs.enqueue(db, "test.ok", {"v": "1"}, key="k1")
        db.commit()
        assert a.id == b.id
        assert jobs.drain(db) == 1
        assert CALLS == ["1"]
        db.refresh(a)
        assert a.state == jobs.JobState.SUCCEEDED and a.finished_at is not None


def test_bounded_retries_then_dead() -> None:
    with new_session() as db:
        job = jobs.enqueue(db, "test.flaky", {}, max_attempts=2)
        db.commit()
        jobs.run_one(db)
        db.refresh(job)
        assert job.state == jobs.JobState.FAILED and job.error_category == "upstream"
        assert job.run_after > datetime.now(UTC)  # backoff: not immediately due
        assert jobs.run_one(db) is None
        job.run_after = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
        jobs.run_one(db)
        db.refresh(job)
        assert job.state == jobs.JobState.DEAD and job.attempts == 2
        assert jobs.run_one(db) is None  # never retried forever


def test_permanent_error_and_unknown_kind_go_dead() -> None:
    with new_session() as db:
        a = jobs.enqueue(db, "test.bad", {})
        b = jobs.enqueue(db, "no.such.kind", {})
        db.commit()
        jobs.drain(db)
        db.refresh(a)
        db.refresh(b)
        assert (a.state, a.error_category) == (jobs.JobState.DEAD, "invalid_input")
        assert (b.state, b.error_category) == (jobs.JobState.DEAD, "unknown_kind")


def test_stale_running_job_is_recovered() -> None:
    with new_session() as db:
        job = jobs.enqueue(db, "test.ok", {"v": "s"})
        db.commit()
        claimed = jobs.claim(db, "w1")
        assert claimed is not None and claimed.id == job.id
        assert jobs.claim(db, "w2") is None  # locked, not double-claimed
        job.locked_at = datetime.now(UTC) - jobs.STALE_AFTER - timedelta(minutes=1)
        db.commit()
        assert jobs.recover_stale(db) == 1
        db.refresh(job)
        assert job.state == jobs.JobState.FAILED and job.error_category == "stale"
        assert jobs.run_one(db) is not None
