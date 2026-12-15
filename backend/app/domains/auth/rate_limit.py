"""PostgreSQL-backed fixed-window rate limiting (works across processes and restarts)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.domains.auth.models import RateLimitBucket


@dataclass(frozen=True, slots=True)
class Limit:
    name: str
    max_hits: int
    window: timedelta


# Tuned for humans, hostile to scripts. Keys are anonymised before use.
LOGIN_PER_ACCOUNT = Limit("login_acct", 10, timedelta(minutes=15))
LOGIN_PER_IP = Limit("login_ip", 30, timedelta(minutes=15))
REGISTER_PER_IP = Limit("register_ip", 10, timedelta(hours=1))
EMAIL_PER_ACCOUNT = Limit("email_acct", 5, timedelta(hours=1))
EMAIL_PER_IP = Limit("email_ip", 20, timedelta(hours=1))
TOKEN_PER_IP = Limit("token_ip", 30, timedelta(hours=1))
REAUTH_PER_SESSION = Limit("reauth_sess", 10, timedelta(minutes=15))


def _window_start(now: datetime, window: timedelta) -> datetime:
    seconds = int(window.total_seconds())
    epoch = int(now.timestamp())
    return datetime.fromtimestamp(epoch - epoch % seconds, UTC)


def hit(db: Session, limit: Limit, subject: str, *, now: datetime | None = None) -> None:
    """Count one attempt and commit it immediately, so failed requests (which roll back)
    still count. Call before any business writes. Raises 429 when over the limit."""
    now = now or datetime.now(UTC)
    start = _window_start(now, limit.window)
    key = f"{limit.name}:{subject}"[:128]
    stmt = (
        insert(RateLimitBucket)
        .values(key=key, window_start=start, count=1)
        .on_conflict_do_update(
            index_elements=[RateLimitBucket.key, RateLimitBucket.window_start],
            set_={"count": RateLimitBucket.count + 1},
        )
        .returning(RateLimitBucket.count)
    )
    count = db.execute(stmt).scalar_one()
    db.commit()
    if count > limit.max_hits * get_settings().rate_limit_scale:
        retry_after = int((start + limit.window - now).total_seconds()) + 1
        raise AppError(
            429,
            "rate_limited",
            "Too many attempts. Please wait a few minutes and try again.",
            details=[{"retry_after_seconds": retry_after}],
        )


def purge_expired(db: Session, *, older_than: timedelta = timedelta(days=1)) -> int:
    cutoff = datetime.now(UTC) - older_than
    result = db.execute(delete(RateLimitBucket).where(RateLimitBucket.window_start < cutoff))
    return int(getattr(result, "rowcount", 0) or 0)
