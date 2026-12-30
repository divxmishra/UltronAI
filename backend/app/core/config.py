"""Application configuration.

All settings come from environment variables (prefix ``ULTRON_``) or a local ``.env`` file.
Secrets are typed as ``SecretStr`` so they are never printed in logs or reprs.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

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
    # Which approved email provider sends mail (app.providers.catalog). The local capture is
    # refused in production; Render free blocks SMTP ports, so it uses Brevo's HTTPS API.
    email_provider: Literal["smtp-local-capture", "gmail-smtp", "brevo"] = "smtp-local-capture"
    brevo_api_key: SecretStr = SecretStr("")

    # Private file storage (resumes, learning documents). Never under the web root.
    storage_dir: Path = REPO_ROOT / "var" / "storage"
    # "database" keeps file bytes in PostgreSQL, for hosts whose disk is wiped on restart
    # (decision 0020). The cap keeps a small free database from filling up.
    storage_backend: Literal["local", "database"] = "local"
    storage_db_max_bytes: int = Field(default=600 * 1024 * 1024, ge=1024 * 1024)
    max_resume_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)
    max_document_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)

    # Data rights and retention (CLAUDE.md §16, docs/PRIVACY_AND_RETENTION.md).
    # Append-only copy of the deletion ledger, kept outside the database so deletions made
    # after a backup can be re-applied when that backup is restored. Never under the web root.
    ledger_path: Path = REPO_ROOT / "var" / "ledger" / "deletion-ledger.jsonl"
    export_ttl_hours: int = Field(default=72, ge=1, le=24 * 14)
    backup_retention_days: int = Field(default=90, ge=1, le=365)
    inactive_account_months: int = Field(default=24, ge=6, le=120)
    audit_retention_days: int = Field(default=365, ge=365, le=3650)

    # Backups (docs/BACKUP_RESTORE.md). The key encrypts every bundle (AES-256-GCM); keep a copy
    # outside this machine, or no backup can be restored. Generate one with
    # `python -m app.ops.backup keygen`. Empty key = backups refuse to run.
    backup_key: SecretStr = SecretStr("")
    # Encrypts users' own provider keys (BYOK, CLAUDE.md §12) at rest: 32 random bytes,
    # URL-safe base64 (`python -m app.ops.backup keygen` prints a suitable value). Use a
    # different value from ULTRON_BACKUP_KEY. Empty = BYOK is unavailable.
    secrets_key: SecretStr = SecretStr("")
    backup_dir: Path = REPO_ROOT / "var" / "backups"
    # Run pg_dump/pg_restore inside this container (e.g. the compose `db` service) when the
    # PostgreSQL client tools are not installed on the host. Empty = use tools on PATH.
    backup_pg_container: str = ""

    # Interview sessions (CLAUDE.md §9). Time after the budget runs out to finish the answer,
    # how long without a heartbeat before an active session counts as interrupted (that time
    # is not charged), and how long an unfinished session is kept open before it expires.
    interview_finishing_window_seconds: int = Field(default=120, ge=0, le=900)
    interview_interrupt_after_seconds: int = Field(default=60, ge=20, le=600)
    interview_idle_expiry_hours: int = Field(default=48, ge=1, le=24 * 30)

    # Run the background worker as a thread inside the API process, for hosts that offer one
    # free web service and no separate worker (decision 0020). Off by default.
    embedded_worker: bool = False

    # Provider controls (see app.providers.registry).
    provider_kill_switch: Annotated[list[str], NoDecode] = Field(default_factory=list)
    groq_api_key: SecretStr = SecretStr("")
    # Google sign-in (OAuth client created by the developer; decision 0017). Both empty means
    # the Google button is hidden.
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")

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

    @field_validator("database_url", mode="before")
    @classmethod
    def _psycopg_url(cls, value: object) -> object:
        # Hosted databases (e.g. Neon) hand out postgres:// or postgresql:// URLs; this app
        # uses the psycopg 3 driver, so name it explicitly.
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if isinstance(raw, str):
            for prefix in ("postgres://", "postgresql://"):
                if raw.startswith(prefix):
                    return "postgresql+psycopg://" + raw[len(prefix) :]
        return value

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
        if self.ledger_path.resolve().is_relative_to(self.frontend_dir.resolve()):
            raise ValueError("ULTRON_LEDGER_PATH must not be inside the public web root")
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
