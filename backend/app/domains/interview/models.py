"""Interview sessions, turns, idempotent events, reports, disputes."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk

JsonType = JSON().with_variant(JSONB(), "postgresql")


class SessionState(StrEnum):
    PLANNED = "planned"  # plan shown, not yet started
    ACTIVE = "active"
    PAUSED = "paused"
    INTERRUPTED = "interrupted"  # connection/browser loss detected; needs explicit resume
    COMPLETED = "completed"
    ABANDONED = "abandoned"
    EXPIRED = "expired"


OPEN_STATES = {
    SessionState.PLANNED,
    SessionState.ACTIVE,
    SessionState.PAUSED,
    SessionState.INTERRUPTED,
}

# Allowed transitions; everything else is rejected by the backend.
TRANSITIONS: dict[str, set[str]] = {
    SessionState.PLANNED: {SessionState.ACTIVE, SessionState.ABANDONED, SessionState.EXPIRED},
    SessionState.ACTIVE: {
        SessionState.PAUSED,
        SessionState.INTERRUPTED,
        SessionState.COMPLETED,
        SessionState.ABANDONED,
        SessionState.EXPIRED,
    },
    SessionState.PAUSED: {
        SessionState.ACTIVE,
        SessionState.COMPLETED,
        SessionState.ABANDONED,
        SessionState.EXPIRED,
    },
    SessionState.INTERRUPTED: {
        SessionState.ACTIVE,
        SessionState.COMPLETED,
        SessionState.ABANDONED,
        SessionState.EXPIRED,
    },
    SessionState.COMPLETED: set(),
    SessionState.ABANDONED: set(),
    SessionState.EXPIRED: set(),
}


class InterviewSession(UUIDPk, Timestamps, Base):
    __tablename__ = "interview_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("career_goals.id", ondelete="SET NULL")
    )
    role_slug: Mapped[str | None] = mapped_column(String(80))
    role_title: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False)  # en | hi | hinglish
    mode: Mapped[str] = mapped_column(String(8), nullable=False, default="text")
    strict: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    max_followups: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    topics: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default=SessionState.PLANNED)
    plan: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    current_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(24))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (Index("ix_interview_sessions_user_state", "user_id", "state"),)


class InterviewTurn(UUIDPk, Timestamps, Base):
    __tablename__ = "interview_turns"

    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    index: Mapped[int] = mapped_column(Integer, nullable=False)
    question_id: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    q_type: Mapped[str] = mapped_column(String(16), nullable=False)
    topic: Mapped[str] = mapped_column(String(80), nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="asked")
    answer: Mapped[str | None] = mapped_column(Text)
    draft: Mapped[str | None] = mapped_column(Text)
    reminded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    followups: Mapped[list[dict[str, Any]]] = mapped_column(JsonType, nullable=False, default=list)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    answer_seconds: Mapped[float | None] = mapped_column(Float)
    # How the main answer was given. Speech is recognised on the user's device; only the
    # (user-correctable) text reaches the server. Raw audio is never sent or stored.
    input_mode: Mapped[str | None] = mapped_column(String(8))  # text | voice
    stt_confidence: Mapped[float | None] = mapped_column(Float)

    __table_args__ = (
        Index("uq_interview_turns_session_index", "session_id", "index", unique=True),
    )


class InterviewEvent(UUIDPk, Base):
    __tablename__ = "interview_events"

    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False
    )
    client_event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    from_state: Mapped[str] = mapped_column(String(16), nullable=False)
    to_state: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        Index("uq_interview_events_session_client", "session_id", "client_event_id", unique=True),
    )


class InterviewReport(UUIDPk, Base):
    __tablename__ = "interview_reports"

    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evaluator: Mapped[str] = mapped_column(String(32), nullable=False)
    rubric_version: Mapped[str] = mapped_column(String(48), nullable=False)
    body: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    reassessment_of: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("interview_reports.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ReportDispute(UUIDPk, Timestamps, Base):
    __tablename__ = "interview_disputes"

    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("interview_reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    resolution: Mapped[str | None] = mapped_column(Text)
