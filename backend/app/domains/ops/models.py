"""Service status (incidents, maintenance) and per-user notification state (CLAUDE.md §17, §19)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk, utcnow

JsonType = JSON().with_variant(JSONB(), "postgresql")


class Feature(StrEnum):
    ALL = "all"
    ACCOUNTS = "accounts"
    CAREER = "career"
    INTERVIEWS = "interviews"
    VOICE = "voice"
    LEARNING = "learning"
    EXPORTS = "exports"


class IncidentStatus(StrEnum):
    DEGRADED = "degraded"  # works, slower or partly
    UNAVAILABLE = "unavailable"  # does not work right now
    MAINTENANCE = "maintenance"  # planned; with feature=all, changes are paused for users


class Incident(UUIDPk, Base):
    """A user-visible status notice written by an administrator. No personal data."""

    __tablename__ = "incidents"

    feature: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(String(300), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (Index("ix_incidents_open", "resolved_at"),)


class NotificationState(Base):
    """Notification preferences and dismissed notice ids. Notices themselves are computed from
    the user's own records each time, so no notification content is stored."""

    __tablename__ = "notification_states"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    prefs: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    dismissed: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
