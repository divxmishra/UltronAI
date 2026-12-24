"""Approved-provider registry and routing gate (CLAUDE.md §2, §11, §12).

Every external capability (LLM, embeddings, STT, TTS, email, job sources, backup) is reached
only through this registry. A provider is *usable* only when ALL of the following hold:

* status is APPROVED (research recorded in docs/decisions/ with an evidence date),
* it costs ₹0 to use (no paid plan, no trial credits, no payment method),
* its privacy review passed (no training on our data; retention understood),
* it is not disabled by the kill switch,
* any credential it needs is configured.

There is intentionally no paid fallback path. Adapters call ``require_usable`` before any
network call so that a kill switch or a status change stops new calls immediately.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from app.core.config import Settings, get_settings


class Capability(StrEnum):
    LLM = "llm"
    EMBEDDING = "embedding"
    STT = "stt"
    TTS = "tts"
    EMAIL = "email"
    JOB_SOURCE = "job_source"
    BACKUP = "backup"


class Status(StrEnum):
    APPROVED = "approved"  # verified and allowed to receive calls
    CANDIDATE = "candidate"  # promising; verification incomplete — no calls
    REJECTED = "rejected"  # fails a hard requirement — no calls
    UNVERIFIED = "unverified"  # evidence conflicting/missing — no calls


class Cost(StrEnum):
    FREE = "free"  # usable at ₹0 without a payment method
    TRIAL_ONLY = "trial_only"
    PAID = "paid"


@dataclass(frozen=True, slots=True)
class PrivacyReview:
    trains_on_inputs: bool | None  # None = not established
    default_retention: str
    processing_region: str
    passed: bool


@dataclass(frozen=True, slots=True)
class ProviderEntry:
    id: str
    name: str
    capabilities: frozenset[Capability]
    status: Status
    cost: Cost
    privacy: PrivacyReview
    decision_record: str
    evidence_date: date
    runs_locally: bool = False
    production_allowed: bool = True  # False for development-only tools (e.g. mail capture)
    # Runs entirely in the user's browser (e.g. on-device speech). Recorded for review and
    # disclosure, but the server never calls it, so it is never "usable" for server routing.
    runs_in_browser: bool = False
    credential_setting: str | None = None  # Settings attribute holding the API key
    notes: str = ""
    models: tuple[str, ...] = field(default_factory=tuple)


class ProviderUnavailableError(Exception):
    """No approved free provider can serve the request. Callers must degrade safely."""

    def __init__(self, capability: Capability, reason: str) -> None:
        super().__init__(f"{capability}: {reason}")
        self.capability = capability
        self.reason = reason


def _has_credential(entry: ProviderEntry, settings: Settings) -> bool:
    if entry.credential_setting is None:
        return True
    secret = getattr(settings, entry.credential_setting, None)
    return bool(secret is not None and secret.get_secret_value())


def why_not_usable(entry: ProviderEntry, settings: Settings) -> str | None:
    """Return the first reason a provider may not be called, or None if it is usable."""
    if entry.id in settings.provider_kill_switch:
        return "disabled by kill switch"
    if entry.runs_in_browser:
        return "runs in the user's browser; the server never calls it"
    if entry.status is not Status.APPROVED:
        return f"status is {entry.status.value}"
    if settings.is_production and not entry.production_allowed:
        return "development-only provider"
    if entry.cost is not Cost.FREE:
        return f"cost is {entry.cost.value}; paid usage is not permitted"
    if not entry.privacy.passed or entry.privacy.trains_on_inputs is not False:
        return "privacy review has not passed"
    if not _has_credential(entry, settings):
        return "credential not configured"
    return None


class ProviderRegistry:
    def __init__(self, entries: Iterable[ProviderEntry], settings: Settings | None = None) -> None:
        self._entries = {e.id: e for e in entries}
        self._settings = settings

    @property
    def settings(self) -> Settings:
        return self._settings or get_settings()

    def with_settings(self, settings: Settings) -> ProviderRegistry:
        """The same entries with different settings (used to apply a user's own key)."""
        return ProviderRegistry(self._entries.values(), settings)

    def all(self) -> list[ProviderEntry]:
        return list(self._entries.values())

    def get(self, provider_id: str) -> ProviderEntry | None:
        return self._entries.get(provider_id)

    def usable(self, capability: Capability) -> list[ProviderEntry]:
        return [
            e
            for e in self._entries.values()
            if capability in e.capabilities and why_not_usable(e, self.settings) is None
        ]

    def require_usable(self, provider_id: str, capability: Capability) -> ProviderEntry:
        entry = self._entries.get(provider_id)
        if entry is None or capability not in entry.capabilities:
            raise ProviderUnavailableError(capability, "provider not registered for capability")
        reason = why_not_usable(entry, self.settings)
        if reason is not None:
            raise ProviderUnavailableError(capability, reason)
        return entry


def default_registry() -> ProviderRegistry:
    from app.providers.catalog import CATALOG

    return ProviderRegistry(CATALOG)
