"""Bring Your Own Key (CLAUDE.md §12).

A user may store their own key for an *approved* provider. It is optional and never needed for
basic access. Rules enforced here:

* The key is encrypted at rest with AES-256-GCM under ``ULTRON_SECRETS_KEY`` (a server secret
  outside the database and outside backups' key). The associated data binds the ciphertext to
  the user and provider, so a row copied to another user does not decrypt.
* The key is never returned to the browser and never logged. Only "added on" and "last used"
  are shown.
* BYOK only changes *whose credential* is used. Registry approval, the admin kill switch and
  the privacy review still apply, so BYOK cannot reach an unapproved provider.
* Calls on a user's key do not use the platform's shared quota and do not trip the platform's
  circuit breaker when the user's key is wrong.
"""

from __future__ import annotations

import base64
import os
import uuid
from datetime import datetime

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr
from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, UniqueConstraint, Uuid, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.config import Settings
from app.db.base import Base, Timestamps, UUIDPk, utcnow
from app.providers.registry import ProviderRegistry

# Provider id → the Settings field that holds its credential, and the features it powers.
BYOK_PROVIDERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "groq": ("groq_api_key", ("Learning Hub summaries", "Learning Hub quizzes")),
}
MIN_KEY_LEN = 20
MAX_KEY_LEN = 400


class ByokError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class UserProviderKey(UUIDPk, Timestamps, Base):
    __tablename__ = "user_provider_keys"
    __table_args__ = (UniqueConstraint("user_id", "provider_id", name="uq_user_provider_keys"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider_id: Mapped[str] = mapped_column(String(48), nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def _master(settings: Settings) -> bytes | None:
    raw = settings.secrets_key.get_secret_value().strip()
    if not raw:
        return None
    try:
        key = base64.urlsafe_b64decode(raw.encode())
    except (ValueError, TypeError):
        return None
    return key if len(key) == 32 else None


def enabled(settings: Settings) -> bool:
    return _master(settings) is not None


def _aad(user_id: uuid.UUID, provider_id: str) -> bytes:
    return f"ultron-byok:v1:{user_id}:{provider_id}".encode()


def _require_master(settings: Settings) -> bytes:
    key = _master(settings)
    if key is None:
        raise ByokError("byok_unavailable", "Using your own key isn't available on this server.")
    return key


def _check_provider(provider_id: str) -> None:
    if provider_id not in BYOK_PROVIDERS:
        raise ByokError("unknown_provider", "Keys can't be added for this service.")


def list_keys(db: Session, settings: Settings, user_id: uuid.UUID) -> dict[str, object]:
    rows = {
        r.provider_id: r
        for r in db.scalars(select(UserProviderKey).where(UserProviderKey.user_id == user_id))
    }
    providers = []
    for pid, (_, features) in BYOK_PROVIDERS.items():
        row = rows.get(pid)
        used = row.last_used_at if row else None
        providers.append(
            {
                "provider_id": pid,
                "features": list(features),
                "has_key": row is not None,
                "added_at": row.updated_at.isoformat() if row else None,
                "last_used_at": used.isoformat() if used else None,
            }
        )
    return {"available": enabled(settings), "providers": providers}


def _row(db: Session, user_id: uuid.UUID, provider_id: str) -> UserProviderKey | None:
    return db.scalar(
        select(UserProviderKey).where(
            UserProviderKey.user_id == user_id, UserProviderKey.provider_id == provider_id
        )
    )


def _forget(db: Session, settings: Settings, row: UserProviderKey) -> None:
    """Delete a stored key and record it in the deletion ledger, so a backup restore cannot
    bring it back. Each saved key is a new row, so the ledger never removes a newer key."""
    from app.domains.privacy import ledger
    from app.domains.privacy.models import LedgerKind

    ledger.record(db, settings, LedgerKind.PROVIDER_KEY, row.user_id, row.id)
    db.delete(row)
    db.flush()


def save_key(
    db: Session, settings: Settings, user_id: uuid.UUID, provider_id: str, api_key: str
) -> None:
    from app.domains.privacy import ledger

    _check_provider(provider_id)
    master = _require_master(settings)
    value = api_key.strip()
    if not (MIN_KEY_LEN <= len(value) <= MAX_KEY_LEN) or any(c.isspace() for c in value):
        raise ByokError("invalid_key", "That doesn't look like a valid key. Copy it again.")
    old = _row(db, user_id, provider_id)
    if old is not None:
        _forget(db, settings, old)
    nonce = os.urandom(12)
    ct = AESGCM(master).encrypt(nonce, value.encode(), _aad(user_id, provider_id))
    db.add(UserProviderKey(user_id=user_id, provider_id=provider_id, nonce=nonce, ciphertext=ct))
    db.commit()
    ledger.file_pending(db, settings)


def delete_key(db: Session, settings: Settings, user_id: uuid.UUID, provider_id: str) -> bool:
    from app.domains.privacy import ledger

    _check_provider(provider_id)
    row = _row(db, user_id, provider_id)
    if row is None:
        return False
    _forget(db, settings, row)
    db.commit()
    ledger.file_pending(db, settings)
    return True


def delete_by_id(db: Session, user_id: uuid.UUID, key_id: uuid.UUID) -> bool:
    """Ledger replay: remove one specific stored key if a restore brought it back."""
    row = db.get(UserProviderKey, key_id)
    if row is None or row.user_id != user_id:
        return False
    db.delete(row)
    db.commit()
    return True


def _decrypt(settings: Settings, row: UserProviderKey) -> str | None:
    master = _master(settings)
    if master is None:
        return None
    try:
        return (
            AESGCM(master)
            .decrypt(row.nonce, row.ciphertext, _aad(row.user_id, row.provider_id))
            .decode()
        )
    except InvalidTag:
        # Wrong or rotated server key, or a tampered row: treat as no key.
        return None


def overlay(
    db: Session, user_id: uuid.UUID | None, registry: ProviderRegistry
) -> tuple[ProviderRegistry, set[str]]:
    """A registry whose settings carry the user's own keys, and the providers that use one.

    Approval, kill switch and privacy checks are unchanged: only the credential differs.
    """
    if user_id is None or not enabled(registry.settings):
        return registry, set()
    rows = list(db.scalars(select(UserProviderKey).where(UserProviderKey.user_id == user_id)))
    update: dict[str, SecretStr] = {}
    used: set[str] = set()
    for row in rows:
        spec = BYOK_PROVIDERS.get(row.provider_id)
        value = _decrypt(registry.settings, row)
        if spec is None or value is None:
            continue
        update[spec[0]] = SecretStr(value)
        used.add(row.provider_id)
    if not update:
        return registry, set()
    return registry.with_settings(registry.settings.model_copy(update=update)), used


def mark_used(db: Session, user_id: uuid.UUID, provider_id: str) -> None:
    row = _row(db, user_id, provider_id)
    if row is not None:
        row.last_used_at = utcnow()
        db.commit()
