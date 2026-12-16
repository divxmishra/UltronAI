"""Admin Console data (CLAUDE.md §16, §17): permission grants, a tamper-evident audit log,
and user feedback/issues. No private user content is stored here."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk

JsonType = JSON().with_variant(JSONB(), "postgresql")


class Permission(StrEnum):
    USERS_READ = "users.read"
    USERS_RESTRICT = "users.restrict"
    PROVIDERS_READ = "providers.read"
    PROVIDERS_MANAGE = "providers.manage"
    SOURCES_READ = "sources.read"
    SOURCES_MANAGE = "sources.manage"
    SECURITY_READ = "security.read"
    SYSTEM_READ = "system.read"
    SUPPORT_MANAGE = "support.manage"
    AUDIT_READ = "audit.read"
    INCIDENTS_MANAGE = "incidents.manage"


# Changing state needs a fresh password confirmation (CLAUDE.md §17).
SENSITIVE = frozenset(
    {
        Permission.USERS_RESTRICT,
        Permission.PROVIDERS_MANAGE,
        Permission.SOURCES_MANAGE,
        Permission.INCIDENTS_MANAGE,
    }
)


class AdminGrant(UUIDPk, Base):
    __tablename__ = "admin_grants"
    __table_args__ = (UniqueConstraint("user_id", "permission", name="uq_admin_grants_user_perm"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    permission: Mapped[str] = mapped_column(String(32), nullable=False)
    granted_by: Mapped[str] = mapped_column(String(64), nullable=False)  # "cli" or a user id
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class AdminAuditEvent(UUIDPk, Base):
    """Append-only. Each row hashes the previous one, and a database trigger rejects updates
    and early deletes, so tampering is detectable (CLAUDE.md §16)."""

    __tablename__ = "admin_audit_events"
    __table_args__ = (Index("ix_admin_audit_created", "created_at"),)

    seq: Mapped[int] = mapped_column(nullable=False, unique=True)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)  # user id or "cli"
    action: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    target_type: Mapped[str | None] = mapped_column(String(24))
    target_id: Mapped[str | None] = mapped_column(String(64), index=True)
    details: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False)


class IssueStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


class FeedbackIssue(UUIDPk, Timestamps, Base):
    __tablename__ = "feedback_issues"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # Safe diagnostics only: route, app version, request id. Never page content.
    diagnostics: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=IssueStatus.OPEN)
    admin_note: Mapped[str | None] = mapped_column(Text)
