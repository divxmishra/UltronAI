"""Provider guard: kill switch, circuit breaker, quotas, bounded retries, redacted usage
(CLAUDE.md §11, §21: "Provider outage preserves state and does not invoke a paid provider",
"Provider kill switch stops new calls")."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import new_session
from app.providers import guard
from app.providers.registry import (
    Capability,
    Cost,
    PrivacyReview,
    ProviderEntry,
    ProviderRegistry,
    ProviderUnavailableError,
    Status,
)

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]

_OK_PRIVACY = PrivacyReview(False, "none", "test", True)


def _entry(pid: str = "fake", **kw: Any) -> ProviderEntry:
    base: dict[str, Any] = dict(
        id=pid,
        name="Fake",
        capabilities=frozenset({Capability.STT}),
        status=Status.APPROVED,
        cost=Cost.FREE,
        privacy=_OK_PRIVACY,
        decision_record="test",
        evidence_date=date(2026, 12, 16),
    )
    base.update(kw)
    return ProviderEntry(**base)


def _reg(settings: Settings, *entries: ProviderEntry) -> ProviderRegistry:
    return ProviderRegistry(entries or (_entry(),), settings)


def _call(reg: ProviderRegistry, fn: Any, **kw: Any) -> Any:
    with new_session() as db:
        return guard.guarded_call(
            db,
            provider_id=kw.pop("provider_id", "fake"),
            capability=Capability.STT,
            feature="test",
            fn=fn,
            registry=reg,
            sleep=lambda _s: None,
            **kw,
        )


def _usage() -> list[guard.ProviderUsage]:
    with new_session() as db:
        return list(
            db.scalars(select(guard.ProviderUsage).order_by(guard.ProviderUsage.created_at))
        )


def test_success_records_redacted_usage(settings: Settings) -> None:
    uid = uuid.uuid4()
    assert _call(_reg(settings), lambda: "transcript text", user_id=uid) == "transcript text"
    (u,) = _usage()
    assert (u.outcome, u.provider_id, u.feature, u.user_id) == ("ok", "fake", "test", uid)
    # Only metadata columns exist: no place to store content.
    cols = set(guard.ProviderUsage.__table__.columns.keys())
    assert not cols & {"prompt", "text", "audio", "payload", "response", "content"}


@pytest.mark.parametrize(
    "entry_kw, reason",
    [
        ({"status": Status.CANDIDATE}, "status is candidate"),
        ({"cost": Cost.PAID}, "paid usage is not permitted"),
        ({"privacy": PrivacyReview(None, "?", "?", False)}, "privacy review"),
        ({"credential_setting": "groq_api_key"}, "credential not configured"),
    ],
)
def test_unusable_providers_are_never_called(
    settings: Settings, entry_kw: dict[str, Any], reason: str
) -> None:
    called = []
    with pytest.raises(ProviderUnavailableError, match=reason):
        _call(_reg(settings, _entry(**entry_kw)), lambda: called.append(1))
    assert called == []
    assert _usage()[0].outcome == "refused"


def test_kill_switch_stops_new_calls(settings: Settings) -> None:
    s = settings.model_copy(update={"provider_kill_switch": ["fake"]})
    called = []
    with pytest.raises(ProviderUnavailableError, match="kill switch"):
        _call(_reg(s), lambda: called.append(1))
    assert called == []


def test_retries_are_bounded_and_open_the_circuit(settings: Settings) -> None:
    reg = _reg(settings)
    attempts = []

    def flaky() -> None:
        attempts.append(1)
        raise guard.RetryableProviderError("timeout")

    for _ in range(guard.FAILURE_THRESHOLD):
        with pytest.raises(ProviderUnavailableError, match="isn't responding"):
            _call(reg, flaky)
    assert len(attempts) == guard.MAX_ATTEMPTS * guard.FAILURE_THRESHOLD
    # Circuit is open: the next call is refused without touching the provider.
    with pytest.raises(ProviderUnavailableError, match="temporarily unavailable"):
        _call(reg, flaky)
    assert len(attempts) == guard.MAX_ATTEMPTS * guard.FAILURE_THRESHOLD
    assert _usage()[-1].error_category == "circuit_open"


def test_success_resets_failures(settings: Settings) -> None:
    reg = _reg(settings)

    def bad() -> None:
        raise guard.PermanentProviderError("bad_request")

    for _ in range(guard.FAILURE_THRESHOLD - 1):
        with pytest.raises(ProviderUnavailableError):
            _call(reg, bad)
    _call(reg, lambda: None)
    with new_session() as db:
        c = db.get(guard.ProviderCircuit, "fake")
        assert c is not None and c.consecutive_failures == 0 and c.open_until is None


def test_provider_quota_shared_across_users(settings: Settings) -> None:
    reg = _reg(settings)
    q = (guard.Quota(window_seconds=60, max_calls=2),)
    _call(reg, lambda: None, user_id=uuid.uuid4(), quotas=q)
    _call(reg, lambda: None, user_id=uuid.uuid4(), quotas=q)
    with pytest.raises(ProviderUnavailableError, match="free quota"):
        _call(reg, lambda: None, user_id=uuid.uuid4(), quotas=q)


def test_per_user_fair_use(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guard, "USER_FAIR_USE", guard.Quota(3600, 1, per_user=True))
    reg = _reg(settings)
    a, b = uuid.uuid4(), uuid.uuid4()
    _call(reg, lambda: None, user_id=a)
    with pytest.raises(ProviderUnavailableError, match="fair-use"):
        _call(reg, lambda: None, user_id=a)
    _call(reg, lambda: None, user_id=b)  # other users unaffected


def test_real_catalog_has_no_usable_ai_provider(settings: Settings) -> None:
    """Nothing is approved yet, so voice and AI features must degrade, never call out."""
    from app.providers.registry import default_registry

    reg = ProviderRegistry(default_registry().all(), settings)
    for cap in (Capability.LLM, Capability.STT, Capability.TTS, Capability.EMBEDDING):
        assert reg.usable(cap) == []
    # On-device browser speech is approved, but the server must never route a call to it.
    browser = reg.get("browser-on-device-speech")
    assert browser is not None and browser.runs_in_browser
    with pytest.raises(ProviderUnavailableError, match="browser"):
        reg.require_usable("browser-on-device-speech", Capability.STT)
    with new_session() as db:
        snap = guard.status_snapshot(db, reg)
    assert all("api_key" not in str(row).lower() for row in snap)
