"""Master profile, profile facts with provenance, change history and career goals.

Every fact row (education, skill, experience, project, certification) carries provenance
(CLAUDE.md §6): where it came from, how well it is supported, the reviewer's decision and
when. Rows created by extraction or interaction start as ``proposed`` and only become part
of the confirmed profile after an explicit user decision.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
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


class EvidenceLevel(StrEnum):
    DECLARED = "declared"  # the user said so
    DOCUMENT = "document"  # appears in a document the user uploaded (not verified)
    CORROBORATED = "corroborated"  # independently corroborated (no mechanism yet)


class SourceKind(StrEnum):
    MANUAL = "manual"
    RESUME = "resume"
    INTERACTION = "interaction"


class ReviewState(StrEnum):
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class EducationStatus(StrEnum):
    PURSUING = "pursuing"
    COMPLETED = "completed"
    DISCONTINUED = "discontinued"
    ON_HOLD = "on_hold"
    AWAITING_RESULTS = "awaiting_results"
    NO_FORMAL = "no_formal_qualification"


class SkillLevel(StrEnum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class ExperienceKind(StrEnum):
    EMPLOYMENT = "employment"
    INTERNSHIP = "internship"
    ACADEMIC = "academic"
    PERSONAL = "personal"


class GoalStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    ACHIEVED = "achieved"
    ARCHIVED = "archived"


def _user_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )


class Provenance:
    """Shared provenance columns for every profile fact."""

    evidence_level: Mapped[str] = mapped_column(
        String(16), nullable=False, default=EvidenceLevel.DECLARED
    )
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False, default=SourceKind.MANUAL)
    # e.g. the resume version a proposal was extracted from. Plain UUID: the source may be
    # deleted while an independently confirmed fact survives (CLAUDE.md §6).
    source_ref: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    source_excerpt: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    review_state: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ReviewState.CONFIRMED
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when a proposal conflicts with an existing confirmed fact; the user must resolve.
    conflicts_with: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    uncertain_fields: Mapped[list[str] | None] = mapped_column(JsonType)


class Profile(UUIDPk, Timestamps, Base):
    __tablename__ = "profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    headline: Mapped[str | None] = mapped_column(String(160))
    current_city: Mapped[str | None] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(32))
    target_cities: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    work_modes: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    job_types: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    open_to_relocation: Mapped[bool | None] = mapped_column(Boolean)
    weekly_learning_hours: Mapped[int | None] = mapped_column(Integer)
    setup_path: Mapped[str | None] = mapped_column(String(16))  # resume | manual
    onboarding_step: Mapped[str | None] = mapped_column(String(32))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class Education(UUIDPk, Timestamps, Provenance, Base):
    __tablename__ = "education_entries"

    user_id: Mapped[uuid.UUID] = _user_fk()
    qualification: Mapped[str] = mapped_column(String(120), nullable=False)
    # Broad level used by deterministic eligibility checks; the qualification text is kept.
    level: Mapped[str | None] = mapped_column(String(24))
    field_of_study: Mapped[str | None] = mapped_column(String(120))
    institution: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    start_month: Mapped[str | None] = mapped_column(String(7))  # YYYY-MM
    end_month: Mapped[str | None] = mapped_column(String(7))
    expected_completion: Mapped[str | None] = mapped_column(String(7))
    # Grading is stored exactly as the user/institution states it. Never converted.
    grading_system: Mapped[str | None] = mapped_column(String(32))
    score: Mapped[str | None] = mapped_column(String(32))
    active_backlogs: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)


class Skill(UUIDPk, Timestamps, Provenance, Base):
    __tablename__ = "skills"

    user_id: Mapped[uuid.UUID] = _user_fk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    normalized: Mapped[str] = mapped_column(String(120), nullable=False)
    level: Mapped[str | None] = mapped_column(String(16))
    evidence: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        # One live row per skill per user; rejected proposals don't block re-adding.
        Index(
            "uq_skills_user_normalized_live",
            "user_id",
            "normalized",
            unique=True,
            postgresql_where=text("review_state <> 'rejected'"),
        ),
    )


class Experience(UUIDPk, Timestamps, Provenance, Base):
    __tablename__ = "experience_entries"

    user_id: Mapped[uuid.UUID] = _user_fk()
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    organization: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(120))
    start_month: Mapped[str | None] = mapped_column(String(7))
    end_month: Mapped[str | None] = mapped_column(String(7))
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    description: Mapped[str | None] = mapped_column(Text)
    skills_used: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)


class Project(UUIDPk, Timestamps, Provenance, Base):
    __tablename__ = "projects"

    user_id: Mapped[uuid.UUID] = _user_fk()
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    role: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(500))
    start_month: Mapped[str | None] = mapped_column(String(7))
    end_month: Mapped[str | None] = mapped_column(String(7))
    skills_used: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    # A project done inside a job/internship links to it so it is never double-counted.
    experience_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("experience_entries.id", ondelete="SET NULL")
    )


class Certification(UUIDPk, Timestamps, Provenance, Base):
    __tablename__ = "certifications"

    user_id: Mapped[uuid.UUID] = _user_fk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    issuer: Mapped[str | None] = mapped_column(String(200))
    issued_month: Mapped[str | None] = mapped_column(String(7))
    expires_month: Mapped[str | None] = mapped_column(String(7))
    credential_id: Mapped[str | None] = mapped_column(String(120))
    url: Mapped[str | None] = mapped_column(String(500))


class ProfileEvent(UUIDPk, Base):
    """Append-only change history for profile facts (who/what/when, before/after)."""

    __tablename__ = "profile_events"

    user_id: Mapped[uuid.UUID] = _user_fk()
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    before: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    after: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class CareerGoal(UUIDPk, Timestamps, Base):
    __tablename__ = "career_goals"

    user_id: Mapped[uuid.UUID] = _user_fk()
    target_role: Mapped[str] = mapped_column(String(160), nullable=False)
    role_slug: Mapped[str | None] = mapped_column(String(80))  # role catalogue link
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=GoalStatus.ACTIVE)
    notes: Mapped[str | None] = mapped_column(Text)
    preferred_resume_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)

    __table_args__ = (
        Index(
            "uq_career_goals_one_primary",
            "user_id",
            unique=True,
            postgresql_where=text("is_primary"),
        ),
        CheckConstraint("char_length(target_role) > 0", name="target_role_not_empty"),
    )
