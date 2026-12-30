"""Transactional email: idempotent ledger + bounded-retry delivery.

The message body (which may contain a one-time link) lives only in memory for the duration of
the send. The database records delivery state, never content.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.domains.email.models import DeliveryStatus, EmailDelivery
from app.providers.email_smtp import EmailSender, EmailSendError, OutgoingEmail, default_sender
from app.providers.registry import ProviderUnavailableError

log = get_logger(__name__)

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = (0.0, 2.0, 8.0)


@dataclass(frozen=True, slots=True)
class PendingEmail:
    delivery_id: uuid.UUID
    message: OutgoingEmail


_sender_factory: Callable[[], EmailSender] = default_sender


def set_sender_factory(factory: Callable[[], EmailSender]) -> None:
    """Test hook: replace the SMTP sender."""
    global _sender_factory
    _sender_factory = factory


def reset_sender_factory() -> None:
    set_sender_factory(default_sender)


def enqueue(
    db: Session,
    *,
    idempotency_key: str,
    user_id: uuid.UUID | None,
    template: str,
    message: OutgoingEmail,
) -> PendingEmail | None:
    """Record a delivery. Returns None if this logical message was already recorded."""
    existing = db.scalar(
        select(EmailDelivery).where(EmailDelivery.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return None
    delivery = EmailDelivery(idempotency_key=idempotency_key, user_id=user_id, template=template)
    db.add(delivery)
    db.flush()
    return PendingEmail(delivery.id, message)


def deliver(
    pending: PendingEmail,
    session_factory: Callable[[], Session],
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Send with bounded retries; updates the ledger. Returns the final status."""
    sender = _sender_factory()
    status = DeliveryStatus.FAILED
    category: str | None = None
    attempts = 0
    for attempt in range(MAX_ATTEMPTS):
        sleep(BACKOFF_SECONDS[attempt])
        attempts = attempt + 1
        try:
            sender.send(pending.message)
        except ProviderUnavailableError as exc:
            category = f"provider_unavailable: {exc.reason}"[:64]
            break
        except EmailSendError as exc:
            category = exc.category
            if not exc.retryable:
                break
            continue
        status = DeliveryStatus.SENT
        category = None
        break

    with session_factory() as db:
        row = db.get(EmailDelivery, pending.delivery_id)
        if row is not None:
            row.status = status
            row.attempts = attempts
            row.error_category = category
            if status == DeliveryStatus.SENT:
                row.sent_at = datetime.now(UTC)
            db.commit()
    log.info(
        "email_delivery",
        extra={"fields": {"status": status, "attempts": attempts, "error": category}},
    )
    return status
