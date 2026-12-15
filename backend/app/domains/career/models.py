"""Job sources, jobs, status history, feedback, saved jobs and match-score history."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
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


class SourceState(StrEnum):
    PROPOSED = "proposed"  # registered, permission not yet verified/approved
    APPROVED = "approved"  # permission evidence recorded and approved by the developer
    PAUSED = "paused"
    DISABLED = "disabled"  # kill switch


class SourceHealth(StrEnum):
    UNKNOWN = "unknown"
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    FAILING = "failing"
    RESTRICTED = "restricted"  # source signalled we are not permitted / rate limited


class JobStatus(StrEnum):
    ACTIVE = "active"
    CLOSED = "closed"
    EXPIRED = "expired"
    UNKNOWN = "unknown"


class SavedStatus(StrEnum):
    INTERESTED = "interested"
    APPLIED = "applied"
    INTERVIEWING = "interviewing"
    REJECTED = "rejected"
    OFFER = "offer"


class JobSource(UUIDPk, Timestamps, Base):
    __tablename__ = "job_sources"

    key: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    domain: Mapped[str] = mapped_column(String(200), nullable=False)
    adapter: Mapped[str] = mapped_column(String(40), nullable=False)  # e.g. greenhouse_board
    method: Mapped[str] = mapped_column(String(40), nullable=False)  # official_api | feed | ...
    config: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    permission_evidence: Mapped[str | None] = mapped_column(Text)
    evidence_checked_on: Mapped[str | None] = mapped_column(String(10))
    decision_record: Mapped[str | None] = mapped_column(String(200))
    access_requirements: Mapped[str | None] = mapped_column(Text)
    rate_limit_per_hour: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    refresh_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default=SourceState.PROPOSED)
    health: Mapped[str] = mapped_column(String(16), nullable=False, default=SourceHealth.UNKNOWN)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class SourceRun(UUIDPk, Base):
    __tablename__ = "job_source_runs"

    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("job_sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    error_category: Mapped[str | None] = mapped_column(String(40))
    fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    excluded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    closed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Job(UUIDPk, Timestamps, Base):
    __tablename__ = "jobs"

    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("job_sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    company: Mapped[str] = mapped_column(String(200), nullable=False)
    company_key: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    role_slug: Mapped[str | None] = mapped_column(String(80), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(120))
    work_mode: Mapped[str | None] = mapped_column(String(16))
    job_type: Mapped[str | None] = mapped_column(String(24))
    salary_text: Mapped[str | None] = mapped_column(String(200))
    compensation: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    requirements: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=JobStatus.UNKNOWN)
    dedup_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("jobs.id", ondelete="SET NULL")
    )

    __table_args__ = (Index("uq_jobs_source_external", "source_id", "external_id", unique=True),)


class JobStatusEvent(UUIDPk, Base):
    __tablename__ = "job_status_events"

    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence: Mapped[str] = mapped_column(String(300), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class JobFeedback(UUIDPk, Timestamps, Base):
    __tablename__ = "job_feedback"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # relevant|not_relevant|...
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("jobs.id", ondelete="CASCADE")
    )
    company_key: Mapped[str | None] = mapped_column(String(200))
    role_slug: Mapped[str | None] = mapped_column(String(80))


class SavedJob(UUIDPk, Timestamps, Base):
    __tablename__ = "saved_jobs"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=SavedStatus.INTERESTED)
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("uq_saved_jobs_user_job", "user_id", "job_id", unique=True),)


class MatchRecord(UUIDPk, Base):
    """Score history: a new row only when inputs, formula or catalogue version change."""

    __tablename__ = "match_records"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    target_kind: Mapped[str] = mapped_column(String(8), nullable=False)  # role | job
    target_key: Mapped[str] = mapped_column(String(80), nullable=False)
    formula_version: Mapped[str] = mapped_column(String(24), nullable=False)
    catalogue_version: Mapped[str] = mapped_column(String(40), nullable=False)
    inputs_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    eligibility: Mapped[str | None] = mapped_column(String(16))
    details: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        Index("ix_match_records_user_target", "user_id", "target_kind", "target_key"),
    )
