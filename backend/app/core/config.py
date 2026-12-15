"""Application configuration.

All settings come from environment variables (prefix ``ULTRON_``) or a local ``.env`` file.
Secrets are typed as ``SecretStr`` so they are never printed in logs or reprs.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]

_PLACEHOLDER_SECRETS = {"", "change-me", "changeme", "secret"}


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


def _split_csv(value: object) -> object:
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ULTRON_",
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Environment = Environment.DEVELOPMENT
    log_level: str = "INFO"
    secret_key: SecretStr = SecretStr("")
    database_url: SecretStr = SecretStr("")
    allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1"]
    )
    frontend_dir: Path = REPO_ROOT / "frontend"

    # Provider controls (see app.providers.registry).
    provider_kill_switch: Annotated[list[str], NoDecode] = Field(default_factory=list)
    groq_api_key: SecretStr = SecretStr("")

    # Untrusted code execution is disabled and cannot be enabled by configuration
    # until an isolated executor is approved (CLAUDE.md §14).
    @property
    def code_execution_enabled(self) -> bool:
        return False

    @field_validator("allowed_hosts", "provider_kill_switch", mode="before")
    @classmethod
    def _csv(cls, value: object) -> object:
        return _split_csv(value)

    @field_validator("log_level")
    @classmethod
    def _level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("invalid log level")
        return level

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.environment is Environment.PRODUCTION:
            key = self.secret_key.get_secret_value()
            if key.lower() in _PLACEHOLDER_SECRETS or len(key) < 32:
                raise ValueError("ULTRON_SECRET_KEY must be a strong value in production")
            if not self.database_url.get_secret_value():
                raise ValueError("ULTRON_DATABASE_URL is required in production")
            if "*" in self.allowed_hosts:
                raise ValueError("wildcard ULTRON_ALLOWED_HOSTS is not allowed in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    return Settings()
