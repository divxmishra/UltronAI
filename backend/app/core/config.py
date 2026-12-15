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

    # Absolute base URL used in emailed links (verification, password reset).
    public_base_url: str = "http://127.0.0.1:8000"

    # Sessions
    session_absolute_days: int = Field(default=30, ge=1, le=90)
    session_idle_days: int = Field(default=7, ge=1, le=30)
    reauth_window_minutes: int = Field(default=10, ge=1, le=60)
    # Multiplies every rate limit. Only the E2E server raises it (many sign-ups from one IP);
    # production refuses any value other than 1.
    rate_limit_scale: int = Field(default=1, ge=1, le=1000)

    # Outbound email (SMTP). Development default: local Mailpit capture (compose `mail` profile).
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_starttls: bool = False
    email_from: str = "ULTRON AI <no-reply@ultron.local>"

    # Private file storage (resumes, learning documents). Never under the web root.
    storage_dir: Path = REPO_ROOT / "var" / "storage"
    max_resume_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)
    max_document_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)

    # Interview sessions (CLAUDE.md §9). Time after the budget runs out to finish the answer,
    # how long without a heartbeat before an active session counts as interrupted (that time
    # is not charged), and how long an unfinished session is kept open before it expires.
    interview_finishing_window_seconds: int = Field(default=120, ge=0, le=900)
    interview_interrupt_after_seconds: int = Field(default=60, ge=20, le=600)
    interview_idle_expiry_hours: int = Field(default=48, ge=1, le=24 * 30)

    # Provider controls (see app.providers.registry).
    provider_kill_switch: Annotated[list[str], NoDecode] = Field(default_factory=list)
    groq_api_key: SecretStr = SecretStr("")

    @property
    def cookie_secure(self) -> bool:
        # Secure cookies require HTTPS. Development and tests run over plain HTTP on
        # loopback/LAN, so they're only enforced in production (where TLS is mandatory).
        return self.environment is Environment.PRODUCTION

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
    def _storage_private(self) -> Settings:
        # Files under the web root would be served publicly by the static mount.
        if self.storage_dir.resolve().is_relative_to(self.frontend_dir.resolve()):
            raise ValueError("ULTRON_STORAGE_DIR must not be inside the public web root")
        return self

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
            if self.rate_limit_scale != 1:
                raise ValueError("ULTRON_RATE_LIMIT_SCALE must be 1 in production")
            if not self.public_base_url.startswith("https://"):
                raise ValueError("ULTRON_PUBLIC_BASE_URL must use https in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    return Settings()
