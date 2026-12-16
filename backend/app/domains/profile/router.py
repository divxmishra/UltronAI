"""Profile, profile facts and career goals: /api/v1/profile/*, /api/v1/goals/*."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Query, Response
from pydantic import ValidationError

from app.domains.auth.deps import AppSettings, CurrentAuth, DbSession
from app.domains.privacy import ledger
from app.domains.privacy.models import LedgerKind
from app.domains.profile import service
from app.domains.profile.schemas import (
    DecisionIn,
    EventOut,
    GoalIn,
    GoalOut,
    GoalPatch,
    ProfileOut,
    ProfilePatch,
)

profile_router = APIRouter(prefix="/profile", tags=["profile"])
goals_router = APIRouter(prefix="/goals", tags=["goals"])

FactKindName = Literal["education", "skills", "experience", "projects", "certifications"]


def _profile_out(db: DbSession, user_id: uuid.UUID) -> ProfileOut:
    p = service.get_profile(db, user_id)
    summary = service.profile_summary(db, user_id)
    db.commit()
    return ProfileOut(
        headline=p.headline,
        current_city=p.current_city,
        phone=p.phone,
        target_cities=p.target_cities or [],
        work_modes=p.work_modes or [],
        job_types=p.job_types or [],
        open_to_relocation=p.open_to_relocation,
        weekly_learning_hours=p.weekly_learning_hours,
        setup_path=p.setup_path,
        onboarding_step=p.onboarding_step,
        confirmed_at=p.confirmed_at,
        version=p.version,
        **summary,
    )


@profile_router.get("", response_model=ProfileOut)
def get_profile(ctx: CurrentAuth, db: DbSession) -> ProfileOut:
    return _profile_out(db, ctx.user.id)


@profile_router.patch("", response_model=ProfileOut)
def patch_profile(body: ProfilePatch, ctx: CurrentAuth, db: DbSession) -> ProfileOut:
    service.patch_profile(db, ctx.user.id, body)
    return _profile_out(db, ctx.user.id)


@profile_router.post("/confirm", response_model=ProfileOut)
def confirm_profile(ctx: CurrentAuth, db: DbSession) -> ProfileOut:
    service.confirm_profile(db, ctx.user.id)
    return _profile_out(db, ctx.user.id)


def _out(fk: service.FactKind, row: Any) -> dict[str, Any]:
    return fk.schema_out.model_validate(row).model_dump(mode="json")


@profile_router.get("/{kind}")
def list_facts(
    kind: FactKindName,
    ctx: CurrentAuth,
    db: DbSession,
    state: Literal["proposed", "confirmed", "rejected"] | None = Query(None),
) -> list[dict[str, Any]]:
    fk = service.kind(kind)
    return [_out(fk, r) for r in service.list_facts(db, fk, ctx.user.id, state)]


@profile_router.post("/{kind}", status_code=201)
def create_fact(
    kind: FactKindName,
    ctx: CurrentAuth,
    db: DbSession,
    body: Annotated[dict[str, Any], Body()],
) -> dict[str, Any]:
    fk = service.kind(kind)
    try:
        data = fk.schema_in.model_validate(body)
    except ValidationError as exc:
        raise service.validation_error(exc) from None
    return _out(fk, service.create_fact(db, fk, ctx.user.id, data))


@profile_router.patch("/{kind}/{fact_id}")
def update_fact(
    kind: FactKindName,
    fact_id: uuid.UUID,
    ctx: CurrentAuth,
    db: DbSession,
    body: Annotated[dict[str, Any], Body()],
) -> dict[str, Any]:
    fk = service.kind(kind)
    return _out(fk, service.update_fact(db, fk, ctx.user.id, fact_id, body))


@profile_router.delete("/{kind}/{fact_id}", status_code=204)
def delete_fact(
    kind: FactKindName, fact_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> Response:
    fk = service.kind(kind)
    ledger.record(db, settings, LedgerKind.PROFILE_FACT, ctx.user.id, f"{kind}:{fact_id}")
    service.delete_fact(db, fk, ctx.user.id, fact_id)
    ledger.file_pending(db, settings)
    return Response(status_code=204)


@profile_router.post("/{kind}/{fact_id}/decision")
def decide(
    kind: FactKindName, fact_id: uuid.UUID, body: DecisionIn, ctx: CurrentAuth, db: DbSession
) -> dict[str, Any] | None:
    fk = service.kind(kind)
    row = service.decide(db, fk, ctx.user.id, fact_id, body.decision, body.edits)
    return _out(fk, row) if row is not None else None


@profile_router.get("/{kind}/{fact_id}/history", response_model=list[EventOut])
def history(kind: FactKindName, fact_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> Any:
    return service.history(db, service.kind(kind), ctx.user.id, fact_id)


# --- goals ------------------------------------------------------------------------------


@goals_router.get("", response_model=list[GoalOut])
def list_goals(ctx: CurrentAuth, db: DbSession) -> Any:
    return service.list_goals(db, ctx.user.id)


@goals_router.post("", response_model=GoalOut, status_code=201)
def create_goal(body: GoalIn, ctx: CurrentAuth, db: DbSession) -> Any:
    return service.create_goal(db, ctx.user.id, body)


@goals_router.patch("/{goal_id}", response_model=GoalOut)
def patch_goal(goal_id: uuid.UUID, body: GoalPatch, ctx: CurrentAuth, db: DbSession) -> Any:
    return service.patch_goal(db, ctx.user.id, goal_id, body)


@goals_router.post("/{goal_id}/primary", response_model=GoalOut)
def make_primary(goal_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> Any:
    return service.set_primary(db, ctx.user.id, goal_id)


@goals_router.delete("/{goal_id}", status_code=204)
def delete_goal(
    goal_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> Response:
    ledger.record(db, settings, LedgerKind.CAREER_GOAL, ctx.user.id, goal_id)
    service.delete_goal(db, ctx.user.id, goal_id)
    ledger.file_pending(db, settings)
    return Response(status_code=204)
