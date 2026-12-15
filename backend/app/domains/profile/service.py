"""Profile business rules. Deterministic code owns ownership, validation and state changes.

Rules enforced here (CLAUDE.md §6):
- Every read/write is scoped to the owner; another user's id behaves as "not found".
- Manual entries are user-declared and confirmed immediately.
- Proposals (from a resume or an interaction) are never part of the confirmed profile until
  the user confirms them. A proposal that conflicts with a confirmed fact is flagged and can
  only replace it through an explicit confirmation.
- Proposed skills are never "advanced" on the strength of a document or interaction alone.
- Every change is appended to ``profile_events`` with before/after values.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.base import utcnow
from app.domains.profile.models import (
    CareerGoal,
    Certification,
    Education,
    EvidenceLevel,
    Experience,
    GoalStatus,
    Profile,
    ProfileEvent,
    Project,
    ReviewState,
    Skill,
    SkillLevel,
    SourceKind,
)
from app.domains.profile.schemas import (
    CertificationIn,
    CertificationOut,
    EducationIn,
    EducationOut,
    ExperienceIn,
    ExperienceOut,
    GoalIn,
    GoalPatch,
    ProfilePatch,
    ProjectIn,
    ProjectOut,
    SkillIn,
    SkillOut,
)

# One of Education | Skill | Experience | Project | Certification (shared Provenance columns).
FactModel = Any


@dataclass(frozen=True)
class FactKind:
    name: str
    # Any: the five fact models share the Provenance columns but no common ORM base type.
    model: Any
    schema_in: type[BaseModel]
    schema_out: type[BaseModel]
    label: str


KINDS: dict[str, FactKind] = {
    "education": FactKind("education", Education, EducationIn, EducationOut, "education entry"),
    "skills": FactKind("skills", Skill, SkillIn, SkillOut, "skill"),
    "experience": FactKind("experience", Experience, ExperienceIn, ExperienceOut, "experience"),
    "projects": FactKind("projects", Project, ProjectIn, ProjectOut, "project"),
    "certifications": FactKind(
        "certifications", Certification, CertificationIn, CertificationOut, "certification"
    ),
}

MAX_FACTS_PER_KIND = 200


def kind(name: str) -> FactKind:
    try:
        return KINDS[name]
    except KeyError:
        raise AppError(404, "not_found", "That section doesn't exist.") from None


def normalize_skill(name: str) -> str:
    return " ".join(name.lower().split())


def _jsonable(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    return value


def snapshot(fk: FactKind, row: FactModel) -> dict[str, Any]:
    data = {f: _jsonable(getattr(row, f)) for f in fk.schema_in.model_fields}
    data["review_state"] = row.review_state
    return data


def _event(
    db: Session,
    user_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    action: str,
    source: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    db.add(
        ProfileEvent(
            user_id=user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            source_kind=source,
            before=before,
            after=after,
        )
    )


def validation_error(exc: ValidationError) -> AppError:
    details = []
    for e in exc.errors():
        loc = [str(p) for p in e["loc"] if p != "__root__"]
        msg = str(e["msg"]).removeprefix("Value error, ")
        details.append({"field": loc[-1] if loc else None, "message": msg})
    return AppError(422, "validation_error", "Please check the highlighted fields.", details)


# --- profile ----------------------------------------------------------------------------


def get_profile(db: Session, user_id: uuid.UUID) -> Profile:
    profile = db.scalar(select(Profile).where(Profile.user_id == user_id))
    if profile is None:
        # Concurrent first requests may race to create the row: insert-if-absent atomically.
        db.execute(
            pg_insert(Profile)
            .values(
                id=uuid.uuid4(),
                user_id=user_id,
                target_cities=[],
                work_modes=[],
                job_types=[],
                version=1,
            )
            .on_conflict_do_nothing(index_elements=["user_id"])
        )
        profile = db.scalars(select(Profile).where(Profile.user_id == user_id)).one()
    return profile


def patch_profile(db: Session, user_id: uuid.UUID, patch: ProfilePatch) -> Profile:
    profile = get_profile(db, user_id)
    changes = patch.model_dump(exclude_unset=True)
    before = {k: _jsonable(getattr(profile, k)) for k in changes}
    for key, value in changes.items():
        if key == "target_cities" and value is not None:
            unique: dict[str, str] = {}
            for city in value:
                clean = " ".join(city.split())
                unique.setdefault(clean.casefold(), clean)
            value = list(unique.values())
        if key in ("target_cities", "work_modes", "job_types") and value is None:
            value = []
        setattr(profile, key, value)
    tracked = {k: v for k, v in changes.items() if k not in ("onboarding_step",)}
    if tracked:
        _event(db, user_id, "profile", profile.id, "update", SourceKind.MANUAL, before, tracked)
    db.commit()
    return profile


def confirm_profile(db: Session, user_id: uuid.UUID) -> Profile:
    profile = get_profile(db, user_id)
    profile.confirmed_at = utcnow()
    profile.version += 1
    profile.onboarding_step = None
    _event(db, user_id, "profile", profile.id, "confirm", SourceKind.MANUAL, None, None)
    db.commit()
    return profile


def profile_summary(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    counts: dict[str, int] = {}
    pending = 0
    for name, fk in KINDS.items():
        rows = db.execute(
            select(fk.model.review_state, func.count())
            .where(fk.model.user_id == user_id)
            .group_by(fk.model.review_state)
        ).all()
        by_state = {state: n for state, n in rows}
        counts[name] = by_state.get(ReviewState.CONFIRMED, 0)
        pending += by_state.get(ReviewState.PROPOSED, 0)
    goals = db.scalar(
        select(func.count())
        .select_from(CareerGoal)
        .where(CareerGoal.user_id == user_id, CareerGoal.status == GoalStatus.ACTIVE)
    )
    counts["goals"] = int(goals or 0)
    profile = get_profile(db, user_id)
    missing = [
        k
        for k, empty in (
            ("education", counts["education"] == 0),
            ("skills", counts["skills"] == 0),
            ("goals", counts["goals"] == 0),
            ("preferences", not profile.work_modes and not profile.target_cities),
        )
        if empty
    ]
    return {"counts": counts, "pending_review": pending, "missing": missing}


# --- facts ------------------------------------------------------------------------------


def _get_fact(db: Session, fk: FactKind, user_id: uuid.UUID, fact_id: uuid.UUID) -> FactModel:
    row = db.scalar(select(fk.model).where(fk.model.id == fact_id, fk.model.user_id == user_id))
    if row is None:
        raise AppError(404, "not_found", f"That {fk.label} wasn't found.")
    return row


def list_facts(
    db: Session, fk: FactKind, user_id: uuid.UUID, state: str | None = None
) -> list[FactModel]:
    stmt = select(fk.model).where(fk.model.user_id == user_id)
    if state:
        stmt = stmt.where(fk.model.review_state == state)
    else:
        stmt = stmt.where(fk.model.review_state != ReviewState.REJECTED)
    return list(db.scalars(stmt.order_by(fk.model.created_at)).all())


def _check_links(db: Session, fk: FactKind, user_id: uuid.UUID, data: dict[str, Any]) -> None:
    if fk.name == "projects" and data.get("experience_id"):
        owned = db.scalar(
            select(Experience.id).where(
                Experience.id == data["experience_id"], Experience.user_id == user_id
            )
        )
        if owned is None:
            raise AppError(
                422,
                "validation_error",
                "Please check the highlighted fields.",
                [{"field": "experience_id", "message": "Choose one of your experience entries."}],
            )


def _check_skill_unique(
    db: Session, user_id: uuid.UUID, normalized: str, exclude: uuid.UUID | None = None
) -> Skill | None:
    stmt = select(Skill).where(
        Skill.user_id == user_id,
        Skill.normalized == normalized,
        Skill.review_state != ReviewState.REJECTED,
    )
    if exclude:
        stmt = stmt.where(Skill.id != exclude)
    return db.scalar(stmt)


def _limit(db: Session, fk: FactKind, user_id: uuid.UUID) -> None:
    n = db.scalar(select(func.count()).select_from(fk.model).where(fk.model.user_id == user_id))
    if (n or 0) >= MAX_FACTS_PER_KIND:
        raise AppError(409, "limit_reached", f"You've reached the limit for this section ({n}).")


def create_fact(db: Session, fk: FactKind, user_id: uuid.UUID, data: BaseModel) -> FactModel:
    """Manual entry: user-declared and confirmed."""
    values = data.model_dump()
    _limit(db, fk, user_id)
    _check_links(db, fk, user_id, values)
    if fk.name == "skills":
        values["normalized"] = normalize_skill(values["name"])
        if _check_skill_unique(db, user_id, values["normalized"]):
            raise AppError(
                409,
                "duplicate",
                "This skill is already in your profile.",
                [{"field": "name", "message": "This skill is already in your profile."}],
            )
    row = fk.model(
        user_id=user_id,
        evidence_level=EvidenceLevel.DECLARED,
        source_kind=SourceKind.MANUAL,
        review_state=ReviewState.CONFIRMED,
        decided_at=utcnow(),
        **values,
    )
    db.add(row)
    db.flush()
    _event(db, user_id, fk.name, row.id, "create", SourceKind.MANUAL, None, snapshot(fk, row))
    db.commit()
    return row


def _merged(fk: FactKind, row: FactModel, patch: dict[str, Any]) -> dict[str, Any]:
    current = {f: getattr(row, f) for f in fk.schema_in.model_fields}
    unknown = set(patch) - set(fk.schema_in.model_fields)
    if unknown:
        raise AppError(
            422,
            "validation_error",
            "Please check the highlighted fields.",
            [{"field": k, "message": "Unknown field."} for k in sorted(unknown)],
        )
    try:
        return fk.schema_in.model_validate({**current, **patch}).model_dump()
    except ValidationError as exc:
        raise validation_error(exc) from None


def update_fact(
    db: Session, fk: FactKind, user_id: uuid.UUID, fact_id: uuid.UUID, patch: dict[str, Any]
) -> FactModel:
    row = _get_fact(db, fk, user_id, fact_id)
    if row.review_state == ReviewState.REJECTED:
        raise AppError(409, "conflict", "Rejected suggestions can't be edited.")
    values = _merged(fk, row, patch)
    _check_links(db, fk, user_id, values)
    if fk.name == "skills":
        values["normalized"] = normalize_skill(values["name"])
        if _check_skill_unique(db, user_id, values["normalized"], exclude=row.id):
            raise AppError(
                409,
                "duplicate",
                "This skill is already in your profile.",
                [{"field": "name", "message": "This skill is already in your profile."}],
            )
    before = snapshot(fk, row)
    for k, v in values.items():
        setattr(row, k, v)
    if row.review_state == ReviewState.CONFIRMED:
        # A user edit of a confirmed fact makes the edited content user-declared.
        row.evidence_level = EvidenceLevel.DECLARED
    _event(db, user_id, fk.name, row.id, "update", SourceKind.MANUAL, before, snapshot(fk, row))
    db.commit()
    return row


def delete_fact(db: Session, fk: FactKind, user_id: uuid.UUID, fact_id: uuid.UUID) -> None:
    row = _get_fact(db, fk, user_id, fact_id)
    _event(db, user_id, fk.name, row.id, "delete", SourceKind.MANUAL, snapshot(fk, row), None)
    db.delete(row)
    db.commit()


def propose_fact(
    db: Session,
    fk: FactKind,
    user_id: uuid.UUID,
    values: dict[str, Any],
    *,
    source: SourceKind,
    source_ref: uuid.UUID | None,
    excerpt: str | None,
    confidence: float | None,
    uncertain: list[str] | None = None,
) -> FactModel | None:
    """Create a proposal from a document or interaction. Never touches confirmed facts.

    Returns None when the proposal duplicates an existing confirmed fact exactly.
    """
    if source == SourceKind.MANUAL:
        raise ValueError("manual entries are not proposals")
    try:
        clean = fk.schema_in.model_validate(values).model_dump()
    except ValidationError as exc:
        raise validation_error(exc) from None
    conflict: FactModel | None = None
    if fk.name == "skills":
        clean["normalized"] = normalize_skill(clean["name"])
        # Never infer Advanced from a document mention or a single interaction (CLAUDE.md §6).
        if clean.get("level") == SkillLevel.ADVANCED:
            clean["level"] = SkillLevel.INTERMEDIATE
            uncertain = sorted({*(uncertain or []), "level"})
        existing = _check_skill_unique(db, user_id, clean["normalized"])
        if existing is not None:
            if existing.review_state == ReviewState.PROPOSED:
                return None  # an identical suggestion is already waiting
            if existing.level == clean.get("level") or clean.get("level") is None:
                return None  # already confirmed; nothing new
            conflict = existing
            # A conflicting skill proposal can't share the live unique slot; keep it as
            # a proposal under a suffixed key until the user resolves it.
            clean["normalized"] = f"{clean['normalized']}#proposal:{uuid.uuid4().hex[:8]}"
    else:
        conflict = _find_conflict(db, fk, user_id, clean)
        if conflict is not None and _same(fk, conflict, clean):
            return None
    _limit(db, fk, user_id)
    row = fk.model(
        user_id=user_id,
        evidence_level=EvidenceLevel.DOCUMENT
        if source == SourceKind.RESUME
        else EvidenceLevel.DECLARED,
        source_kind=source,
        source_ref=source_ref,
        source_excerpt=excerpt[:1000] if excerpt else None,
        confidence=confidence,
        review_state=ReviewState.PROPOSED,
        conflicts_with=conflict.id if conflict is not None else None,
        uncertain_fields=uncertain or None,
        **clean,
    )
    db.add(row)
    db.flush()
    _event(db, user_id, fk.name, row.id, "propose", source, None, snapshot(fk, row))
    return row


_IDENTITY = {
    "education": ("qualification", "institution"),
    "experience": ("title", "organization"),
    "projects": ("name",),
    "certifications": ("name", "issuer"),
}


def _key(value: Any) -> str:
    return " ".join(str(value or "").lower().split())


def _find_conflict(
    db: Session, fk: FactKind, user_id: uuid.UUID, values: dict[str, Any]
) -> FactModel | None:
    keys = _IDENTITY[fk.name]
    for row in list_facts(db, fk, user_id, ReviewState.CONFIRMED):
        if all(_key(getattr(row, k)) == _key(values.get(k)) for k in keys):
            return row
    return None


def _same(fk: FactKind, row: FactModel, values: dict[str, Any]) -> bool:
    return all(
        _key(getattr(row, f)) == _key(values.get(f))
        for f in fk.schema_in.model_fields
        if values.get(f) not in (None, [], "")
    )


def decide(
    db: Session,
    fk: FactKind,
    user_id: uuid.UUID,
    fact_id: uuid.UUID,
    decision: str,
    edits: dict[str, Any] | None,
) -> FactModel | None:
    """Confirm or reject a proposal. Returns the confirmed fact (or None when rejected)."""
    row = _get_fact(db, fk, user_id, fact_id)
    if row.review_state != ReviewState.PROPOSED:
        raise AppError(409, "conflict", "This suggestion has already been reviewed.")
    now = utcnow()
    if decision == "reject":
        before = snapshot(fk, row)
        row.review_state = ReviewState.REJECTED
        row.decided_at = now
        _event(db, user_id, fk.name, row.id, "reject", SourceKind.MANUAL, before, None)
        db.commit()
        return None

    values = _merged(fk, row, edits or {})
    _check_links(db, fk, user_id, values)
    target: FactModel = row
    if row.conflicts_with is not None:
        existing = db.scalar(
            select(fk.model).where(fk.model.id == row.conflicts_with, fk.model.user_id == user_id)
        )
        if existing is not None:
            # Explicit user choice: the confirmed fact takes the proposal's values.
            before = snapshot(fk, existing)
            for k, v in values.items():
                setattr(existing, k, v)
            if fk.name == "skills":
                existing.normalized = normalize_skill(values["name"])
            existing.evidence_level = row.evidence_level
            existing.source_kind = row.source_kind
            existing.source_ref = row.source_ref
            existing.source_excerpt = row.source_excerpt
            existing.decided_at = now
            row.review_state = ReviewState.REJECTED  # superseded; kept for history
            row.decided_at = now
            if fk.name == "skills":
                row.normalized = f"{row.normalized}#merged"
            _event(
                db,
                user_id,
                fk.name,
                existing.id,
                "replace",
                row.source_kind,
                before,
                snapshot(fk, existing),
            )
            db.commit()
            return existing
    if fk.name == "skills":
        values["normalized"] = normalize_skill(values["name"])
        if _check_skill_unique(db, user_id, values["normalized"], exclude=row.id):
            raise AppError(409, "duplicate", "This skill is already in your profile.")
    before = snapshot(fk, row)
    for k, v in values.items():
        setattr(target, k, v)
    target.review_state = ReviewState.CONFIRMED
    target.decided_at = now
    target.conflicts_with = None
    if edits:
        target.evidence_level = EvidenceLevel.DECLARED
    _event(db, user_id, fk.name, row.id, "confirm", SourceKind.MANUAL, before, snapshot(fk, row))
    db.commit()
    return target


def history(
    db: Session, fk: FactKind, user_id: uuid.UUID, fact_id: uuid.UUID
) -> list[ProfileEvent]:
    # History is readable even after deletion, but only by the owner.
    return list(
        db.scalars(
            select(ProfileEvent)
            .where(
                ProfileEvent.user_id == user_id,
                ProfileEvent.entity_type == fk.name,
                ProfileEvent.entity_id == fact_id,
            )
            .order_by(ProfileEvent.created_at, ProfileEvent.id)
        ).all()
    )


# --- goals ------------------------------------------------------------------------------

MAX_GOALS = 10


def list_goals(db: Session, user_id: uuid.UUID) -> list[CareerGoal]:
    return list(
        db.scalars(
            select(CareerGoal)
            .where(CareerGoal.user_id == user_id)
            .order_by(CareerGoal.is_primary.desc(), CareerGoal.created_at)
        ).all()
    )


def _goal(db: Session, user_id: uuid.UUID, goal_id: uuid.UUID) -> CareerGoal:
    goal = db.scalar(
        select(CareerGoal).where(CareerGoal.id == goal_id, CareerGoal.user_id == user_id)
    )
    if goal is None:
        raise AppError(404, "not_found", "That goal wasn't found.")
    return goal


def create_goal(db: Session, user_id: uuid.UUID, data: GoalIn) -> CareerGoal:
    goals = list_goals(db, user_id)
    if len(goals) >= MAX_GOALS:
        raise AppError(409, "limit_reached", f"You can have up to {MAX_GOALS} goals.")
    if any(_key(g.target_role) == _key(data.target_role) for g in goals):
        raise AppError(
            409,
            "duplicate",
            "You already have this goal.",
            [{"field": "target_role", "message": "You already have this goal."}],
        )
    has_primary = any(g.is_primary for g in goals)
    if data.make_primary and has_primary:
        for g in goals:
            g.is_primary = False
        db.flush()
    from app.domains.career.catalog import match_role

    role = match_role(data.target_role)
    goal = CareerGoal(
        user_id=user_id,
        target_role=data.target_role,
        role_slug=role.slug if role else None,
        notes=data.notes,
        # The very first goal is primary; later goals only become primary on request.
        is_primary=data.make_primary or not has_primary,
        status=GoalStatus.ACTIVE,
    )
    db.add(goal)
    db.flush()
    _event(
        db,
        user_id,
        "goal",
        goal.id,
        "create",
        SourceKind.MANUAL,
        None,
        {"target_role": goal.target_role, "is_primary": goal.is_primary},
    )
    db.commit()
    return goal


def patch_goal(db: Session, user_id: uuid.UUID, goal_id: uuid.UUID, patch: GoalPatch) -> CareerGoal:
    goal = _goal(db, user_id, goal_id)
    changes = patch.model_dump(exclude_unset=True)
    before = {k: _jsonable(getattr(goal, k)) for k in changes}
    if changes.get("target_role"):
        from app.domains.career.catalog import match_role

        role = match_role(changes["target_role"])
        goal.role_slug = role.slug if role else None
    for k, v in changes.items():
        if v is None and k in ("target_role", "status"):
            continue
        setattr(goal, k, v)
    _event(
        db,
        user_id,
        "goal",
        goal.id,
        "update",
        SourceKind.MANUAL,
        before,
        {k: _jsonable(v) for k, v in changes.items()},
    )
    db.commit()
    return goal


def set_primary(db: Session, user_id: uuid.UUID, goal_id: uuid.UUID) -> CareerGoal:
    goal = _goal(db, user_id, goal_id)
    if goal.status != GoalStatus.ACTIVE:
        raise AppError(409, "conflict", "Only an active goal can be your primary goal.")
    for g in list_goals(db, user_id):
        g.is_primary = False
    db.flush()
    goal.is_primary = True
    _event(db, user_id, "goal", goal.id, "primary", SourceKind.MANUAL, None, None)
    db.commit()
    return goal


def delete_goal(db: Session, user_id: uuid.UUID, goal_id: uuid.UUID) -> None:
    goal = _goal(db, user_id, goal_id)
    _event(
        db,
        user_id,
        "goal",
        goal.id,
        "delete",
        SourceKind.MANUAL,
        {"target_role": goal.target_role, "is_primary": goal.is_primary},
        None,
    )
    db.delete(goal)
    db.commit()
