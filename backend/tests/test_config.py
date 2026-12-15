from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Environment, Settings


def test_production_rejects_placeholder_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment=Environment.PRODUCTION,
            secret_key="change-me",  # type: ignore[arg-type]
            database_url="postgresql+psycopg://x@y/z",  # type: ignore[arg-type]
        )


def test_production_rejects_relaxed_rate_limits() -> None:
    with pytest.raises(ValidationError, match="RATE_LIMIT_SCALE"):
        Settings(
            environment=Environment.PRODUCTION,
            secret_key="x" * 40,  # type: ignore[arg-type]
            database_url="postgresql+psycopg://x@y/z",  # type: ignore[arg-type]
            public_base_url="https://ultron.example",
            rate_limit_scale=50,
        )


def test_production_rejects_wildcard_hosts() -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment=Environment.PRODUCTION,
            secret_key="x" * 40,  # type: ignore[arg-type]
            database_url="postgresql+psycopg://x@y/z",  # type: ignore[arg-type]
            allowed_hosts=["*"],
        )


def test_secrets_are_not_revealed_in_repr() -> None:
    s = Settings(secret_key="super-secret-value-1234567890", database_url="postgresql://u:pw@h/d")  # type: ignore[arg-type]
    assert "super-secret-value" not in repr(s)
    assert "pw@h" not in repr(s)


def test_csv_settings_parse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ULTRON_ALLOWED_HOSTS", "a.test, b.test")
    monkeypatch.setenv("ULTRON_PROVIDER_KILL_SWITCH", "groq")
    s = Settings()
    assert s.allowed_hosts == ["a.test", "b.test"]
    assert s.provider_kill_switch == ["groq"]


def test_code_execution_cannot_be_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ULTRON_CODE_EXECUTION_ENABLED", "true")
    assert Settings().code_execution_enabled is False
