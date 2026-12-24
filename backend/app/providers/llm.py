"""LLM access for features that need generated text (CLAUDE.md §11, §12).

- Every call goes through ``guarded_call`` (registry approval, kill switches, circuit breaker,
  quotas, bounded retries, redacted usage records). With no approved LLM provider, which is
  the state until the developer approves one, ``generate`` raises
  ``ProviderUnavailableError`` and features show their "not available yet" state.
- Output is JSON only and is validated with a Pydantic model; anything that does not validate
  counts as a failed call. The model never gets tools.
- Only providers in ``TRANSPORTS`` can be called. The Groq transport uses the standard library
  (no extra dependency) against Groq's OpenAI-compatible chat completions endpoint.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from typing import Protocol

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.providers import byok
from app.providers.guard import (
    PermanentProviderError,
    RetryableProviderError,
    guarded_call,
)
from app.providers.registry import (
    Capability,
    ProviderRegistry,
    ProviderUnavailableError,
    default_registry,
)

TIMEOUT_SECONDS = 30
MAX_OUTPUT_TOKENS = 2000
# Groq sits behind a firewall that rejects the default Python user agent (error 1010).
# A generic product name only; no personal or account details.
USER_AGENT = "ultron-ai/1.0"


class Transport(Protocol):
    def __call__(self, *, system: str, user: str, model: str, settings: Settings) -> str: ...


def groq_transport(*, system: str, user: str, model: str, settings: Settings) -> str:
    """One chat completion in JSON mode. Returns the message content (a JSON string)."""
    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.2,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "response_format": {"type": "json_object"},
            # gpt-oss models reason before answering; keep that short so the answer fits
            # inside the token budget and the free per-minute token limit.
            "reasoning_effort": "low",
        }
    ).encode()
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {settings.groq_api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310
            payload = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        # Never include the response body: it may echo the request.
        if exc.code == 429 or exc.code >= 500:
            raise RetryableProviderError(f"http_{exc.code}") from None
        raise PermanentProviderError(f"http_{exc.code}") from None
    except (TimeoutError, urllib.error.URLError):
        raise RetryableProviderError("network") from None
    try:
        return str(payload["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError):
        raise PermanentProviderError("bad_response") from None


# Provider id → (transport, default model). Only providers listed here can ever be called.
TRANSPORTS: dict[str, tuple[Transport, str]] = {
    "groq": (groq_transport, "openai/gpt-oss-120b"),
}


def available(
    registry: ProviderRegistry | None = None,
    db: Session | None = None,
    user_id: uuid.UUID | None = None,
) -> str | None:
    """Id of the first approved, configured LLM provider we have a transport for, or None.

    With ``db`` and ``user_id``, a provider counts as configured when the user stored their
    own key for it (BYOK), even if the server has none.
    """
    reg = registry or default_registry()
    if db is not None:
        reg, _ = byok.overlay(db, user_id, reg)
    for entry in reg.usable(Capability.LLM):
        if entry.id in TRANSPORTS:
            return entry.id
    return None


def generate[M: BaseModel](
    db: Session,
    *,
    feature: str,
    system: str,
    user: str,
    model_cls: type[M],
    user_id: uuid.UUID | None,
    registry: ProviderRegistry | None = None,
    transports: dict[str, tuple[Transport, str]] | None = None,
) -> M:
    # A user's own key (BYOK) replaces only the credential; approval and kill switches stay.
    reg, own_keys = byok.overlay(db, user_id, registry or default_registry())
    table = transports or TRANSPORTS
    provider_id = None
    for entry in reg.usable(Capability.LLM):
        if entry.id in table:
            provider_id = entry.id
            break
    if provider_id is None:
        raise ProviderUnavailableError(Capability.LLM, "no approved AI provider is configured")
    transport, model = table[provider_id]
    settings = reg.settings

    def call() -> M:
        raw = transport(system=system, user=user, model=model, settings=settings)
        try:
            return model_cls.model_validate(json.loads(raw))
        except (json.JSONDecodeError, ValidationError):
            raise RetryableProviderError("invalid_output") from None

    fn: Callable[[], M] = call
    uses_own_key = provider_id in own_keys
    result = guarded_call(
        db,
        provider_id=provider_id,
        capability=Capability.LLM,
        feature=feature,
        fn=fn,
        user_id=user_id,
        registry=reg,
        byok=uses_own_key,
    )
    if uses_own_key and user_id is not None:
        byok.mark_used(db, user_id, provider_id)
    return result
