"""Email ledger: idempotency, bounded retries, honest status, provider gate."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.config import Environment, Settings
from app.db.session import new_session
from app.domains.email import service as email_service
from app.domains.email.models import EmailDelivery
from app.providers.catalog import CATALOG
from app.providers.email_smtp import SMTP_PROVIDER_ID, EmailSendError, OutgoingEmail
from app.providers.registry import Capability, ProviderRegistry, ProviderUnavailableError

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]

MSG = OutgoingEmail(to="a@example.com", subject="s", text="t")


class FlakySender:
    def __init__(self, errors: list[Exception]) -> None:
        self.errors = errors
        self.calls = 0

    def send(self, message: OutgoingEmail) -> None:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)


def _enqueue(key: str = "k1") -> email_service.PendingEmail | None:
    with new_session() as db:
        pending = email_service.enqueue(
            db, idempotency_key=key, user_id=None, template="t", message=MSG
        )
        db.commit()
        return pending


def _row(key: str = "k1") -> EmailDelivery:
    with new_session() as db:
        row = db.scalar(select(EmailDelivery).where(EmailDelivery.idempotency_key == key))
        assert row is not None
        return row


def test_enqueue_is_idempotent() -> None:
    assert _enqueue() is not None
    assert _enqueue() is None


@pytest.fixture
def no_sleep() -> list[float]:
    return []


def test_retryable_failure_retries_then_succeeds(no_sleep: list[float]) -> None:
    sender = FlakySender([EmailSendError("smtp_unreachable", retryable=True)])
    email_service.set_sender_factory(lambda: sender)
    try:
        pending = _enqueue()
        assert pending is not None
        status = email_service.deliver(pending, new_session, sleep=no_sleep.append)
    finally:
        email_service.reset_sender_factory()
    assert status == "sent" and sender.calls == 2
    row = _row()
    assert row.status == "sent" and row.attempts == 2 and row.sent_at is not None


def test_retries_are_bounded(no_sleep: list[float]) -> None:
    sender = FlakySender([EmailSendError("smtp_unreachable", retryable=True)] * 10)
    email_service.set_sender_factory(lambda: sender)
    try:
        pending = _enqueue()
        assert pending is not None
        status = email_service.deliver(pending, new_session, sleep=no_sleep.append)
    finally:
        email_service.reset_sender_factory()
    assert status == "failed" and sender.calls == email_service.MAX_ATTEMPTS
    assert _row().error_category == "smtp_unreachable"


def test_permanent_failure_is_not_retried(no_sleep: list[float]) -> None:
    sender = FlakySender([EmailSendError("recipient_refused", retryable=False)])
    email_service.set_sender_factory(lambda: sender)
    try:
        pending = _enqueue()
        assert pending is not None
        email_service.deliver(pending, new_session, sleep=no_sleep.append)
    finally:
        email_service.reset_sender_factory()
    assert sender.calls == 1 and _row().status == "failed"


def test_unavailable_provider_fails_without_retry(no_sleep: list[float]) -> None:
    class Blocked:
        calls = 0

        def send(self, message: OutgoingEmail) -> None:
            Blocked.calls += 1
            raise ProviderUnavailableError(Capability.EMAIL, "disabled by kill switch")

    email_service.set_sender_factory(Blocked)
    try:
        pending = _enqueue()
        assert pending is not None
        assert email_service.deliver(pending, new_session, sleep=no_sleep.append) == "failed"
    finally:
        email_service.reset_sender_factory()
    assert Blocked.calls == 1
    assert (_row().error_category or "").startswith("provider_unavailable")


def test_local_capture_not_usable_in_production() -> None:
    prod = Settings(
        environment=Environment.PRODUCTION,
        secret_key="x" * 40,  # type: ignore[arg-type]
        database_url="postgresql+psycopg://u@h/d",  # type: ignore[arg-type]
        public_base_url="https://ultron.example",
    )
    with pytest.raises(ProviderUnavailableError, match="development-only"):
        ProviderRegistry(CATALOG, prod).require_usable(SMTP_PROVIDER_ID, Capability.EMAIL)


def test_kill_switch_blocks_email() -> None:
    s = Settings(provider_kill_switch=[SMTP_PROVIDER_ID])
    with pytest.raises(ProviderUnavailableError, match="kill switch"):
        ProviderRegistry(CATALOG, s).require_usable(SMTP_PROVIDER_ID, Capability.EMAIL)
