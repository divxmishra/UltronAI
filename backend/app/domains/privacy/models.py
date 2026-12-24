"""Data-rights records: deletion ledger, export requests, retention choices (CLAUDE.md §16)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk, utcnow


class LedgerKind(StrEnum):
    """What a ledger entry deletes. ``subject`` is the record id (or ``kind:id`` for facts)."""

    USER = "user"
    RESUME = "resume"
    LEARNING_DOCUMENT = "learning_document"
    LEARNING_HISTORY = "learning_history"  # subject = owner; everything up to requested_at
    INTERVIEW_SESSION = "interview_session"
    PRACTICE_ATTEMPT = "practice_attempt"
    ROADMAP = "roadmap"
    CAREER_GOAL = "career_goal"
    PROFILE_FACT = "profile_fact"
    LEARNING_QUIZ = "learning_quiz"
    PROVIDER_KEY = "provider_key"  # subject = the stored key row id (never the key)


class DeletionLedger(UUIDPk, Base):
    """One row per deletion. Holds identifiers only (no names, emails or content), so it can
    outlive the data and be replayed after a backup restore. No foreign keys on purpose."""

    __tablename__ = "deletion_ledger"

    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str] = mapped_column(String(16), nullable=False, default="user")
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    # Every backup taken before requested_at has expired after this moment.
    backups_clear_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # When the entry was appended to the ledger file outside the database.
    filed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExportStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"
    EXPIRED = "expired"


class ExportRequest(UUIDPk, Base):
    __tablename__ = "export_requests"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ExportStatus.PENDING)
    storage_key: Mapped[str | None] = mapped_column(String(80))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    error_category: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RetentionSetting(Base):
    """Per-user auto-delete choices. Null means keep until the user deletes it."""

    __tablename__ = "retention_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    interviews_days: Mapped[int | None] = mapped_column(Integer)
    practice_days: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
