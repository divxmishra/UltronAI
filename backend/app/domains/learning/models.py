"""Learning Hub: per-user document library, chunks with locations, search history."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk

JsonType = JSON().with_variant(JSONB(), "postgresql")


class DocStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class LearningDocument(UUIDPk, Timestamps, Base):
    __tablename__ = "learning_documents"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    filename: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=DocStatus.UPLOADED)
    error_code: Mapped[str | None] = mapped_column(String(32))
    error_message: Mapped[str | None] = mapped_column(String(300))
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    flagged_chunks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DocumentChunk(UUIDPk, Base):
    __tablename__ = "document_chunks"

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("learning_documents.id", ondelete="CASCADE"), nullable=False
    )
    # Denormalised owner for defence in depth: every query filters on it too.
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    location: Mapped[str] = mapped_column(String(80), nullable=False)
    page: Mapped[int | None] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(200))
    # Text that looks like instructions to an AI. Kept as data, flagged, never obeyed.
    suspicious: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True), nullable=True
    )

    __table_args__ = (
        Index("uq_document_chunks_doc_ordinal", "document_id", "ordinal", unique=True),
        Index("ix_document_chunks_user_doc", "user_id", "document_id"),
        Index("ix_document_chunks_tsv", "tsv", postgresql_using="gin"),
    )


class LearningQuery(UUIDPk, Base):
    __tablename__ = "learning_queries"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question: Mapped[str] = mapped_column(String(500), nullable=False)
    document_ids: Mapped[list[str]] = mapped_column(JsonType, nullable=False)
    chunk_ids: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    abstained: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class LearningQuiz(UUIDPk, Base):
    """A quiz generated from the user's selected documents. Each question keeps the chunk it
    was written from; the correct answers are never sent to the browser before submission."""

    __tablename__ = "learning_quizzes"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_ids: Mapped[list[str]] = mapped_column(JsonType, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False)
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JsonType, nullable=False)
    provider: Mapped[str] = mapped_column(String(60), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class QuizAttempt(UUIDPk, Base):
    __tablename__ = "learning_quiz_attempts"

    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("learning_quizzes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    answers: Mapped[list[int | None]] = mapped_column(JsonType, nullable=False)
    correct: Mapped[int] = mapped_column(Integer, nullable=False)
    answered: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    # [{topic, correct, answered}] — topics come from the cited document sections.
    by_topic: Mapped[list[dict[str, Any]]] = mapped_column(JsonType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
