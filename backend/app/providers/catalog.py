"""Provider catalogue — the reviewed state of every external integration.

Changing a status to APPROVED requires a dated decision record in docs/decisions/ and the
developer's approval. Nothing here is APPROVED yet (Phase 0): research is recorded, but
account-level limits and Hindi/English/Hinglish benchmarks are still outstanding.
"""

from __future__ import annotations

from datetime import date

from app.providers.registry import Capability, Cost, PrivacyReview, ProviderEntry, Status

_RESEARCH = "docs/decisions/0005-llm-and-embedding-providers.md"
_RESEARCHED_ON = date(2026, 12, 15)

CATALOG: tuple[ProviderEntry, ...] = (
    ProviderEntry(
        id="smtp-local-capture",
        name="Local SMTP capture (Mailpit)",
        capabilities=frozenset({Capability.EMAIL}),
        status=Status.APPROVED,
        cost=Cost.FREE,
        privacy=PrivacyReview(
            trains_on_inputs=False,
            default_retention="in-memory/local container only; nothing leaves the machine",
            processing_region="developer machine",
            passed=True,
        ),
        decision_record="docs/decisions/0007-email-delivery.md",
        evidence_date=date(2026, 12, 16),
        runs_locally=True,
        production_allowed=False,
        notes="Captures mail locally for development and tests. Never delivers to real inboxes.",
    ),
    ProviderEntry(
        id="browser-on-device-speech",
        name="Browser on-device speech (Web Speech API, processLocally) and local voices",
        capabilities=frozenset({Capability.STT, Capability.TTS}),
        status=Status.APPROVED,
        cost=Cost.FREE,
        privacy=PrivacyReview(
            trains_on_inputs=False,
            default_retention="none — recognition runs on the user's device; audio is never "
            "sent to ULTRON or to a cloud service (processLocally=true, localService voices)",
            processing_region="the user's own device",
            passed=True,
        ),
        decision_record="docs/decisions/0011-on-device-voice.md",
        evidence_date=date(2026, 12, 16),
        runs_locally=True,
        runs_in_browser=True,
        notes="Client-side only. Recognition needs Chrome 139+ with an installed language "
        "pack; otherwise the interview stays in text mode. Never falls back to cloud "
        "recognition. Hindi/Hinglish accuracy not yet benchmarked.",
    ),
    ProviderEntry(
        id="groq",
        name="GroqCloud",
        capabilities=frozenset({Capability.LLM, Capability.STT}),
        status=Status.CANDIDATE,
        cost=Cost.FREE,
        privacy=PrivacyReview(
            trains_on_inputs=False,
            default_retention="none by default; up to 30 days only for abuse/reliability "
            "investigation; Zero Data Retention available",
            processing_region="United States (GCP)",
            passed=False,  # pending: ZDR enabled on account, cross-border disclosure text
        ),
        decision_record=_RESEARCH,
        evidence_date=_RESEARCHED_ON,
        credential_setting="groq_api_key",
        models=(
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "whisper-large-v3",
            "whisper-large-v3-turbo",
        ),
        notes="Free-plan limits are per organisation and must be read from the account's "
        "Limits page. Preview models are excluded (no DPA, may be discontinued).",
    ),
    ProviderEntry(
        id="local-multilingual-e5-small",
        name="intfloat/multilingual-e5-small (local, CPU, ONNX)",
        capabilities=frozenset({Capability.EMBEDDING}),
        status=Status.CANDIDATE,
        cost=Cost.FREE,
        privacy=PrivacyReview(
            trains_on_inputs=False,
            default_retention="none — runs inside our own infrastructure",
            processing_region="same host as the application",
            passed=True,
        ),
        decision_record=_RESEARCH,
        evidence_date=_RESEARCHED_ON,
        runs_locally=True,
        models=("intfloat/multilingual-e5-small",),
        notes="384-dim. Pending: Hindi/Hinglish retrieval benchmark, RAM/latency on target.",
    ),
    ProviderEntry(
        id="gemini-api-free",
        name="Google Gemini API (unpaid quota)",
        capabilities=frozenset({Capability.LLM, Capability.EMBEDDING}),
        status=Status.REJECTED,
        cost=Cost.FREE,
        privacy=PrivacyReview(
            trains_on_inputs=True,
            default_retention="content used to improve Google products; human review possible",
            processing_region="Google global",
            passed=False,
        ),
        decision_record=_RESEARCH,
        evidence_date=_RESEARCHED_ON,
        notes="Rejected for user data: unpaid-service terms permit product-improvement use.",
    ),
    ProviderEntry(
        id="cerebras",
        name="Cerebras Inference",
        capabilities=frozenset({Capability.LLM}),
        status=Status.REJECTED,
        cost=Cost.TRIAL_ONLY,
        privacy=PrivacyReview(
            trains_on_inputs=None,
            default_retention="not established",
            processing_region="not established",
            passed=False,
        ),
        decision_record=_RESEARCH,
        evidence_date=_RESEARCHED_ON,
        notes="Official docs: no renewing no-cost tier; trial credits only.",
    ),
    ProviderEntry(
        id="mistral-free",
        name="Mistral La Plateforme (free mode)",
        capabilities=frozenset({Capability.LLM, Capability.EMBEDDING}),
        status=Status.UNVERIFIED,
        cost=Cost.FREE,
        privacy=PrivacyReview(
            trains_on_inputs=None,
            default_retention="conflicting public evidence",
            processing_region="EU (reported)",
            passed=False,
        ),
        decision_record=_RESEARCH,
        evidence_date=_RESEARCHED_ON,
        notes="Conflicting reports on free API availability and training defaults.",
    ),
)
