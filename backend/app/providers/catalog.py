"""Provider catalogue — the reviewed state of every external integration.

Changing a status to APPROVED requires a dated decision record in docs/decisions/ and the
developer's approval. GroqCloud is approved for text (LLM) only (decision 0016) and Gmail
SMTP for email (decision 0019); every other external provider is still a candidate, rejected
or unverified.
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
        id="gmail-smtp",
        name="Gmail SMTP (developer's Google account, app password)",
        capabilities=frozenset({Capability.EMAIL}),
        status=Status.APPROVED,
        cost=Cost.FREE,
        privacy=PrivacyReview(
            trains_on_inputs=False,
            default_retention="sent messages stay in the sending account's Sent folder under "
            "Google's terms; only the recipient address and the message are sent",
            processing_region="Google (global)",
            passed=True,
        ),
        decision_record="docs/decisions/0019-gmail-smtp-email.md",
        evidence_date=date(2026, 12, 24),
        credential_setting="smtp_password",
        notes="Approved by the developer on 2026-12-24 for a VM deployment. Not usable on "
        "Render free web services, which block outbound SMTP ports (decision 0020).",
    ),
    ProviderEntry(
        id="brevo",
        name="Brevo transactional email (HTTPS API)",
        capabilities=frozenset({Capability.EMAIL}),
        # Candidate until the developer approves sending recipients' addresses to Brevo.
        status=Status.CANDIDATE,
        cost=Cost.FREE,
        # Brevo's DPA limits processing to the customer's instructions but does not say
        # anything explicit about model training, so the review is not marked passed yet.
        privacy=PrivacyReview(
            trains_on_inputs=None,
            default_retention="Brevo keeps transactional logs (recipient, subject, events) "
            "under its terms; message bodies hold only a one-time link or a short notice",
            processing_region="European Union (OVH France/Germany, Google Cloud Belgium)",
            passed=False,
        ),
        decision_record="docs/decisions/0020-render-neon-hosting.md",
        evidence_date=date(2026, 12, 29),
        credential_setting="brevo_api_key",
        notes="Free plan: 300 emails/day, no card (Brevo's pricing pages, 2026-12-29). A "
        "gmail.com sender is replaced by a Brevo address, so mail may say it is from Brevo.",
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
        # LLM only. Whisper (speech to text) would send users' audio and needs its own
        # privacy decision and developer approval; until then it is not listed here.
        capabilities=frozenset({Capability.LLM}),
        status=Status.APPROVED,
        cost=Cost.FREE,
        privacy=PrivacyReview(
            trains_on_inputs=False,
            default_retention="none: organisation-wide Zero Data Retention is enabled "
            "(inputs and outputs not logged; checked on the account 2026-12-23)",
            processing_region="United States (disclosed to users before use)",
            passed=True,
        ),
        decision_record="docs/decisions/0016-groq-llm-approval.md",
        evidence_date=date(2026, 12, 23),
        credential_setting="groq_api_key",
        models=("openai/gpt-oss-120b",),
        notes="Approved by the developer on 2026-12-23 for text features (Learning Hub "
        "summaries and quizzes). Free plan: 10 requests/min, 100 requests/day, 8K tokens/min, "
        "200K tokens/day for the whole account. Enforced below those limits by the guard.",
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
