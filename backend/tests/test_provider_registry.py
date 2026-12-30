"""The registry must never route to a paid, unreviewed, privacy-failing or killed provider."""

from __future__ import annotations

from datetime import date

import pytest

from app.core.config import Settings
from app.providers.catalog import CATALOG
from app.providers.registry import (
    Capability,
    Cost,
    PrivacyReview,
    ProviderEntry,
    ProviderRegistry,
    ProviderUnavailableError,
    Status,
)

_OK_PRIVACY = PrivacyReview(
    trains_on_inputs=False, default_retention="none", processing_region="x", passed=True
)


def _entry(**overrides: object) -> ProviderEntry:
    base: dict[str, object] = {
        "id": "p1",
        "name": "P1",
        "capabilities": frozenset({Capability.LLM}),
        "status": Status.APPROVED,
        "cost": Cost.FREE,
        "privacy": _OK_PRIVACY,
        "decision_record": "docs/decisions/x.md",
        "evidence_date": date(2026, 12, 15),
    }
    base.update(overrides)
    return ProviderEntry(**base)  # type: ignore[arg-type]


def _registry(*entries: ProviderEntry, **settings: object) -> ProviderRegistry:
    return ProviderRegistry(entries, Settings(**settings))  # type: ignore[arg-type]


def test_approved_free_private_provider_is_usable() -> None:
    reg = _registry(_entry())
    assert [e.id for e in reg.usable(Capability.LLM)] == ["p1"]
    assert reg.require_usable("p1", Capability.LLM).id == "p1"


@pytest.mark.parametrize("cost", [Cost.PAID, Cost.TRIAL_ONLY])
def test_paid_or_trial_provider_never_usable(cost: Cost) -> None:
    reg = _registry(_entry(cost=cost))
    assert reg.usable(Capability.LLM) == []
    with pytest.raises(ProviderUnavailableError, match="paid usage is not permitted"):
        reg.require_usable("p1", Capability.LLM)


@pytest.mark.parametrize("status", [Status.CANDIDATE, Status.REJECTED, Status.UNVERIFIED])
def test_unapproved_provider_never_usable(status: Status) -> None:
    assert _registry(_entry(status=status)).usable(Capability.LLM) == []


@pytest.mark.parametrize("trains", [True, None])
def test_provider_that_may_train_on_inputs_is_not_usable(trains: bool | None) -> None:
    privacy = PrivacyReview(
        trains_on_inputs=trains, default_retention="?", processing_region="?", passed=True
    )
    assert _registry(_entry(privacy=privacy)).usable(Capability.LLM) == []


def test_kill_switch_stops_new_calls() -> None:
    reg = _registry(_entry(), provider_kill_switch=["p1"])
    with pytest.raises(ProviderUnavailableError, match="kill switch"):
        reg.require_usable("p1", Capability.LLM)


def test_missing_credential_blocks_use() -> None:
    reg = _registry(_entry(credential_setting="groq_api_key"), groq_api_key="")
    with pytest.raises(ProviderUnavailableError, match="credential"):
        reg.require_usable("p1", Capability.LLM)


def test_wrong_capability_rejected() -> None:
    with pytest.raises(ProviderUnavailableError):
        _registry(_entry()).require_usable("p1", Capability.TTS)


def test_only_recorded_approvals_exist() -> None:
    # Local tools (dev-only, or on the user's own device), GroqCloud for text only (approved
    # by the developer 2026-12-23, decision 0016) and Gmail SMTP for email (approved
    # 2026-12-24, decision 0019). Any other approval must come with its own decision record
    # and an update here.
    approved = {e.id: e for e in CATALOG if e.status is Status.APPROVED}
    assert set(approved) == {"smtp-local-capture", "browser-on-device-speech", "groq", "gmail-smtp"}
    for e in approved.values():
        if e.id not in {"groq", "gmail-smtp"}:
            assert e.runs_locally and (not e.production_allowed or e.runs_in_browser)
    groq = approved["groq"]
    assert groq.capabilities == frozenset({Capability.LLM})  # no audio (Whisper) approval
    assert groq.cost is Cost.FREE
    assert groq.privacy.passed and groq.privacy.trains_on_inputs is False
    assert groq.decision_record == "docs/decisions/0016-groq-llm-approval.md"
    assert groq.credential_setting == "groq_api_key"
    gmail = approved["gmail-smtp"]
    assert gmail.capabilities == frozenset({Capability.EMAIL})
    assert gmail.decision_record == "docs/decisions/0019-gmail-smtp-email.md"
    assert gmail.credential_setting == "smtp_password"
    # Brevo would receive recipients' addresses: it stays a candidate until the developer
    # approves it (decision 0020).
    brevo = next(e for e in CATALOG if e.id == "brevo")
    assert brevo.status is Status.CANDIDATE and not brevo.privacy.passed


def test_catalog_entries_reference_decision_records() -> None:
    ids = [e.id for e in CATALOG]
    assert len(ids) == len(set(ids))
    for e in CATALOG:
        assert e.decision_record.startswith("docs/decisions/")
