"""Runtime guard for every external provider call (CLAUDE.md §11, §12, §17).

``guarded_call`` is the only way adapters reach the network. In order it:

1. checks the registry (approved, ₹0, privacy passed, not kill-switched, credential set);
2. checks the circuit breaker: after ``FAILURE_THRESHOLD`` consecutive failures the provider
   is skipped until ``open_until``, so a failing service isn't hammered;
3. checks quotas: the provider's free-tier windows (shared across all users, API and workers)
   plus a per-user fair-use window;
4. runs the call with a bounded number of retries for retryable errors (no infinite retry);
5. records one redacted usage event: provider, capability, feature, outcome, error category,
   latency and units. Never prompts, transcripts, audio, documents or credentials.

When any check fails it raises ``ProviderUnavailableError`` and the caller degrades safely
(text mode, passage mode, manual entry). There is no paid fallback.

State lives in Postgres so limits hold across processes; counting uses the usage table, and
the circuit row is updated under a row lock.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Uuid, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.logging import get_logger
from app.db.base import Base, UUIDPk
from app.providers.registry import (
    Capability,
    ProviderRegistry,
    ProviderUnavailableError,
    default_registry,
)

log = get_logger(__name__)

FAILURE_THRESHOLD = 3
OPEN_SECONDS = 120
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = (0.5, 1.5)


@dataclass(frozen=True, slots=True)
class Quota:
    window_seconds: int
    max_calls: int
    per_user: bool = False


# Kept just under each provider's real free-tier numbers, read from the account (CLAUDE.md
# §25), so we stop before the provider starts refusing. Windows are rolling.
DEFAULT_QUOTAS: dict[str, tuple[Quota, ...]] = {
    # Groq free plan, read 2026-12-23: 10 requests/min and 100 requests/day per account.
    "groq": (
        Quota(window_seconds=60, max_calls=9),
        Quota(window_seconds=86_400, max_calls=90),
        Quota(window_seconds=86_400, max_calls=25, per_user=True),  # one user can't use it all
    ),
}
USER_FAIR_USE = Quota(window_seconds=3600, max_calls=120, per_user=True)

# Calls made on a user's own key (BYOK) are counted under ``<provider>:byok`` so they never use
# the platform's shared free quota. They still get per-user limits that protect this server;
# the provider's own limits on the user's account apply on top.
BYOK_QUOTAS: tuple[Quota, ...] = (
    Quota(window_seconds=60, max_calls=9, per_user=True),
    Quota(window_seconds=86_400, max_calls=500, per_user=True),
)


def usage_account(provider_id: str, byok: bool) -> str:
    return f"{provider_id}:byok" if byok else provider_id


class ProviderUsage(UUIDPk, Base):
    __tablename__ = "provider_usage"

    provider_id: Mapped[str] = mapped_column(String(48), nullable=False)
    capability: Mapped[str] = mapped_column(String(16), nullable=False)
    feature: Mapped[str] = mapped_column(String(48), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # no FK: survives account deletion
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)  # ok | error | refused
    error_category: Mapped[str | None] = mapped_column(String(48))
    latency_ms: Mapped[float | None] = mapped_column(Float)
    units: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()"), index=True
    )


class ProviderControl(Base):
    """Runtime kill switch set from the Admin Console. Disabling stops new calls at once;
    there is never an automatic fallback to another provider (CLAUDE.md §16)."""

    __tablename__ = "provider_controls"

    provider_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    disabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reason: Mapped[str | None] = mapped_column(String(300))
    updated_by: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


def admin_disabled(db: Session, provider_id: str) -> bool:
    c = db.get(ProviderControl, provider_id)
    return bool(c and c.disabled)


class ProviderCircuit(Base):
    __tablename__ = "provider_circuits"

    provider_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    open_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_category: Mapped[str | None] = mapped_column(String(48))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class RetryableProviderError(Exception):
    """Transient failure (timeout, 429, 5xx). ``category`` is a short, non-sensitive label."""

    def __init__(self, category: str) -> None:
        super().__init__(category)
        self.category = category


class PermanentProviderError(Exception):
    def __init__(self, category: str) -> None:
        super().__init__(category)
        self.category = category


def now() -> datetime:
    return datetime.now(UTC)


def _record(
    db: Session,
    provider_id: str,
    capability: Capability,
    feature: str,
    user_id: uuid.UUID | None,
    outcome: str,
    category: str | None,
    latency_ms: float | None,
    units: int = 1,
) -> None:
    db.add(
        ProviderUsage(
            provider_id=provider_id,
            capability=capability.value,
            feature=feature[:48],
            user_id=user_id,
            outcome=outcome,
            error_category=category,
            latency_ms=latency_ms,
            units=units,
        )
    )


def _circuit(db: Session, provider_id: str) -> ProviderCircuit:
    db.execute(
        pg_insert(ProviderCircuit)
        .values(provider_id=provider_id, consecutive_failures=0)
        .on_conflict_do_nothing(index_elements=["provider_id"])
    )
    row = db.scalars(
        select(ProviderCircuit).where(ProviderCircuit.provider_id == provider_id).with_for_update()
    ).one()
    return row


def circuit_open(db: Session, provider_id: str, at: datetime | None = None) -> bool:
    row = db.get(ProviderCircuit, provider_id)
    return bool(row and row.open_until and row.open_until > (at or now()))


def _count(db: Session, provider_id: str, q: Quota, user_id: uuid.UUID | None, at: datetime) -> int:
    stmt = select(func.coalesce(func.sum(ProviderUsage.units), 0)).where(
        ProviderUsage.provider_id == provider_id,
        ProviderUsage.outcome != "refused",
        ProviderUsage.created_at > at - timedelta(seconds=q.window_seconds),
    )
    if q.per_user:
        stmt = stmt.where(ProviderUsage.user_id == user_id)
    return int(db.scalar(stmt) or 0)


def quota_reason(
    db: Session,
    provider_id: str,
    user_id: uuid.UUID | None,
    units: int = 1,
    at: datetime | None = None,
    quotas: tuple[Quota, ...] | None = None,
) -> str | None:
    at = at or now()
    checks = quotas if quotas is not None else DEFAULT_QUOTAS.get(provider_id, ())
    checks = (*checks, USER_FAIR_USE) if user_id is not None else checks
    for q in checks:
        if q.per_user and user_id is None:
            continue
        if _count(db, provider_id, q, user_id, at) + units > q.max_calls:
            return "fair-use limit reached" if q.per_user else "free quota reached"
    return None


def guarded_call[T](
    db: Session,
    *,
    provider_id: str,
    capability: Capability,
    feature: str,
    fn: Callable[[], T],
    user_id: uuid.UUID | None = None,
    units: int = 1,
    registry: ProviderRegistry | None = None,
    quotas: tuple[Quota, ...] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    byok: bool = False,
) -> T:
    """``byok`` marks a call made on the user's own key: approval, kill switches and retries
    are unchanged, but usage is counted separately and the platform circuit is not touched."""
    reg = registry or default_registry()
    real_id = provider_id
    provider_id = usage_account(real_id, byok)
    if byok and user_id is None:
        raise ValueError("a BYOK call needs a user")
    try:
        reg.require_usable(real_id, capability)
    except ProviderUnavailableError as exc:
        _record(db, provider_id, capability, feature, user_id, "refused", "not_usable", None, 0)
        db.commit()
        raise exc from None
    if admin_disabled(db, real_id):
        _record(db, provider_id, capability, feature, user_id, "refused", "admin_disabled", None, 0)
        db.commit()
        raise ProviderUnavailableError(capability, "disabled by an administrator")
    at = now()
    if not byok and circuit_open(db, provider_id, at):
        _record(db, provider_id, capability, feature, user_id, "refused", "circuit_open", None, 0)
        db.commit()
        raise ProviderUnavailableError(capability, "temporarily unavailable after repeated errors")
    reason = quota_reason(db, provider_id, user_id, units, at, BYOK_QUOTAS if byok else quotas)
    if reason:
        _record(db, provider_id, capability, feature, user_id, "refused", "quota", None, 0)
        db.commit()
        raise ProviderUnavailableError(capability, reason)

    last: str = "unknown"
    for attempt in range(MAX_ATTEMPTS):
        started = time.monotonic()
        try:
            result = fn()
        except RetryableProviderError as exc:
            last = exc.category
            _record(
                db,
                provider_id,
                capability,
                feature,
                user_id,
                "error",
                last,
                (time.monotonic() - started) * 1000,
                0,
            )
            db.commit()
            if attempt < MAX_ATTEMPTS - 1:
                sleep(BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)])
                continue
            break
        except PermanentProviderError as exc:
            last = exc.category
            _record(
                db,
                provider_id,
                capability,
                feature,
                user_id,
                "error",
                last,
                (time.monotonic() - started) * 1000,
                0,
            )
            if byok:
                db.commit()
                message = (
                    "the service refused your own key; check or replace it in Settings"
                    if last in {"http_401", "http_403"}
                    else "the service returned an error"
                )
                raise ProviderUnavailableError(capability, message) from None
            _failure(db, provider_id, last)
            db.commit()
            raise ProviderUnavailableError(capability, "the service returned an error") from None
        latency = (time.monotonic() - started) * 1000
        _record(db, provider_id, capability, feature, user_id, "ok", None, latency, units)
        if not byok:
            c = _circuit(db, provider_id)
            c.consecutive_failures = 0
            c.open_until = None
            c.updated_at = now()
        db.commit()
        log.info(
            "provider_call",
            extra={
                "fields": {
                    "provider": provider_id,
                    "capability": capability.value,
                    "feature": feature,
                    "latency_ms": round(latency),
                }
            },
        )
        return result
    if not byok:
        _failure(db, provider_id, last)
    db.commit()
    raise ProviderUnavailableError(capability, "the service isn't responding")


def _failure(db: Session, provider_id: str, category: str) -> None:
    c = _circuit(db, provider_id)
    c.consecutive_failures += 1
    c.last_error_category = category
    c.updated_at = now()
    if c.consecutive_failures >= FAILURE_THRESHOLD:
        c.open_until = now() + timedelta(seconds=OPEN_SECONDS)
        log.warning(
            "provider_circuit_open",
            extra={"fields": {"provider": provider_id, "category": category}},
        )


def status_snapshot(
    db: Session, registry: ProviderRegistry | None = None
) -> list[dict[str, object]]:
    """Non-secret provider status for the (future) admin console and feature flags."""
    from app.providers.registry import why_not_usable

    reg = registry or default_registry()
    at = now()
    out: list[dict[str, object]] = []
    for e in reg.all():
        since = at - timedelta(hours=24)
        rows = db.execute(
            select(ProviderUsage.outcome, func.count())
            .where(ProviderUsage.provider_id == e.id, ProviderUsage.created_at > since)
            .group_by(ProviderUsage.outcome)
        ).all()
        out.append(
            {
                "id": e.id,
                "name": e.name,
                "capabilities": sorted(c.value for c in e.capabilities),
                "status": e.status.value,
                "usable": why_not_usable(e, reg.settings) is None and not admin_disabled(db, e.id),
                "reason": why_not_usable(e, reg.settings),
                "circuit_open": circuit_open(db, e.id, at),
                "admin_disabled": admin_disabled(db, e.id),
                "last_24h": {str(k): int(v) for k, v in rows},
            }
        )
    return out
