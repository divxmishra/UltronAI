"""Career roadmaps (CLAUDE.md §8): versioned proposals, user approval, shared task progress."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk

JsonType = JSON().with_variant(JSONB(), "postgresql")


class VersionStatus(StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class TaskStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    SKIPPED = "skipped"


class Roadmap(UUIDPk, Timestamps, Base):
    __tablename__ = "roadmaps"
    __table_args__ = (UniqueConstraint("goal_id", name="uq_roadmaps_goal"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("career_goals.id", ondelete="CASCADE"), nullable=False
    )
    hours_per_week: Mapped[int] = mapped_column(Integer, nullable=False)
    schedule_start: Mapped[date] = mapped_column(Date, nullable=False)
    accepted_version: Mapped[int | None] = mapped_column(Integer)


class RoadmapVersion(UUIDPk, Base):
    __tablename__ = "roadmap_versions"
    __table_args__ = (UniqueConstraint("roadmap_id", "number", name="uq_roadmap_versions_number"),)

    roadmap_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("roadmaps.id", ondelete="CASCADE"), nullable=False, index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    generator_version: Mapped[str] = mapped_column(String(24), nullable=False)
    # What the proposal was built from: catalogue/formula versions, inputs hash, skill gaps.
    basis: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    tasks: Mapped[list[dict[str, Any]]] = mapped_column(JsonType, nullable=False)
    diff: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaskProgress(UUIDPk, Timestamps, Base):
    """Progress per user and task key. Keys are skill-based, so the same foundation task is
    shared by every roadmap that contains it (CLAUDE.md §8 shared foundations)."""

    __tablename__ = "roadmap_task_progress"
    __table_args__ = (UniqueConstraint("user_id", "task_key", name="uq_task_progress_user_key"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    task_key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence_note: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
