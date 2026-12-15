"""Pydantic contracts for the profile API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.domains.profile.models import (
    EducationStatus,
    ExperienceKind,
    GoalStatus,
    SkillLevel,
)

Month = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Name200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Opt120 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None
Opt200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None
Url = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=500, pattern=r"^https?://")
]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]

WorkMode = Literal["remote", "hybrid", "onsite"]
JobType = Literal["full_time", "internship", "apprenticeship", "graduate_trainee"]
EducationLevel = Literal[
    "none",
    "secondary",
    "higher_secondary",
    "certificate",
    "diploma",
    "undergraduate",
    "postgraduate",
    "doctorate",
    "other",
]
GradingSystem = Literal[
    "cgpa_10", "cgpa_4", "percentage", "gpa_4", "grade", "pass_fail", "other", "none"
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _check_range(start: str | None, end: str | None) -> None:
    if start and end and end < start:
        raise ValueError("End date can't be before the start date.")


# --- profile ----------------------------------------------------------------------------


class ProfilePatch(Strict):
    headline: Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] | None = None
    current_city: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = (
        None
    )
    phone: Annotated[str, StringConstraints(pattern=r"^\+?[0-9 ()-]{7,20}$")] | None = None
    target_cities: Annotated[list[Tag], Field(max_length=20)] | None = None
    work_modes: Annotated[list[WorkMode], Field(max_length=3)] | None = None
    job_types: Annotated[list[JobType], Field(max_length=4)] | None = None
    open_to_relocation: bool | None = None
    weekly_learning_hours: Annotated[int, Field(ge=0, le=80)] | None = None
    setup_path: Literal["resume", "manual"] | None = None
    onboarding_step: (
        Literal["start", "basics", "education", "skills", "goals", "preferences", "review"] | None
    ) = None


class ProfileOut(BaseModel):
    headline: str | None
    current_city: str | None
    phone: str | None
    target_cities: list[str]
    work_modes: list[str]
    job_types: list[str]
    open_to_relocation: bool | None
    weekly_learning_hours: int | None
    setup_path: str | None
    onboarding_step: str | None
    confirmed_at: datetime | None
    version: int
    counts: dict[str, int]
    pending_review: int
    missing: list[str]


# --- facts ------------------------------------------------------------------------------


class ProvenanceOut(BaseModel):
    id: uuid.UUID
    evidence_level: str
    source_kind: str
    source_ref: uuid.UUID | None
    source_excerpt: str | None
    confidence: float | None
    review_state: str
    decided_at: datetime | None
    conflicts_with: uuid.UUID | None
    uncertain_fields: list[str] | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EducationIn(Strict):
    qualification: Short
    level: EducationLevel | None = None
    field_of_study: Opt120 = None
    institution: Opt200 = None
    status: EducationStatus
    start_month: Month | None = None
    end_month: Month | None = None
    expected_completion: Month | None = None
    grading_system: GradingSystem | None = None
    score: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None = None
    active_backlogs: Annotated[int, Field(ge=0, le=99)] | None = None
    notes: LongText = None

    @model_validator(mode="after")
    def _dates(self) -> EducationIn:
        _check_range(self.start_month, self.end_month)
        if self.score and self.grading_system in (None, "none"):
            raise ValueError("Choose the grading system your score uses.")
        return self


class EducationOut(ProvenanceOut):
    qualification: str
    level: str | None
    field_of_study: str | None
    institution: str | None
    status: str
    start_month: str | None
    end_month: str | None
    expected_completion: str | None
    grading_system: str | None
    score: str | None
    active_backlogs: int | None
    notes: str | None


class SkillIn(Strict):
    name: Tag
    level: SkillLevel | None = None
    evidence: LongText = None


class SkillOut(ProvenanceOut):
    name: str
    normalized: str
    level: str | None
    evidence: str | None


class ExperienceIn(Strict):
    kind: ExperienceKind
    title: Short
    organization: Opt200 = None
    location: Opt120 = None
    start_month: Month | None = None
    end_month: Month | None = None
    is_current: bool = False
    description: LongText = None
    skills_used: Annotated[list[Tag], Field(max_length=40)] = []

    @model_validator(mode="after")
    def _dates(self) -> ExperienceIn:
        _check_range(self.start_month, self.end_month)
        if self.is_current and self.end_month:
            raise ValueError("A current role has no end date.")
        return self


class ExperienceOut(ProvenanceOut):
    kind: str
    title: str
    organization: str | None
    location: str | None
    start_month: str | None
    end_month: str | None
    is_current: bool
    description: str | None
    skills_used: list[str]


class ProjectIn(Strict):
    name: Short
    role: Opt120 = None
    description: LongText = None
    url: Url | None = None
    start_month: Month | None = None
    end_month: Month | None = None
    skills_used: Annotated[list[Tag], Field(max_length=40)] = []
    experience_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _dates(self) -> ProjectIn:
        _check_range(self.start_month, self.end_month)
        return self


class ProjectOut(ProvenanceOut):
    name: str
    role: str | None
    description: str | None
    url: str | None
    start_month: str | None
    end_month: str | None
    skills_used: list[str]
    experience_id: uuid.UUID | None


class CertificationIn(Strict):
    name: Name200
    issuer: Opt200 = None
    issued_month: Month | None = None
    expires_month: Month | None = None
    credential_id: Opt120 = None
    url: Url | None = None

    @model_validator(mode="after")
    def _dates(self) -> CertificationIn:
        _check_range(self.issued_month, self.expires_month)
        return self


class CertificationOut(ProvenanceOut):
    name: str
    issuer: str | None
    issued_month: str | None
    expires_month: str | None
    credential_id: str | None
    url: str | None


class DecisionIn(Strict):
    decision: Literal["confirm", "reject"]
    # Optional edits applied together with confirmation ("accept with edits").
    edits: dict[str, object] | None = None


class EventOut(BaseModel):
    id: uuid.UUID
    action: str
    source_kind: str
    before: dict[str, object] | None
    after: dict[str, object] | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- goals ------------------------------------------------------------------------------


class GoalIn(Strict):
    target_role: Short
    notes: LongText = None
    make_primary: bool = False

    @field_validator("target_role")
    @classmethod
    def _role(cls, v: str) -> str:
        return " ".join(v.split())


class GoalPatch(Strict):
    target_role: Short | None = None
    notes: LongText = None
    status: GoalStatus | None = None
    preferred_resume_id: uuid.UUID | None = None


class GoalOut(BaseModel):
    id: uuid.UUID
    target_role: str
    role_slug: str | None
    is_primary: bool
    status: str
    notes: str | None
    preferred_resume_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
