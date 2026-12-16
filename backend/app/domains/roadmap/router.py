"""Roadmap API: /api/v1/roadmaps/*."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from app.domains.auth.deps import AppSettings, CurrentAuth, DbSession
from app.domains.privacy import ledger
from app.domains.privacy.models import LedgerKind
from app.domains.roadmap import service

roadmap_router = APIRouter(prefix="/roadmaps", tags=["roadmaps"])

Hours = Annotated[int, Field(ge=1, le=60)]


class CreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal_id: uuid.UUID
    hours_per_week: Hours = 5


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["accept", "reject"]


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours_per_week: Hours | None = None
    reschedule_from_today: bool = False


class ProgressIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["not_started", "in_progress", "done", "skipped"]
    evidence_note: Annotated[str | None, Field(max_length=1000)] = None


@roadmap_router.get("")
def overview(ctx: CurrentAuth, db: DbSession) -> list[dict[str, Any]]:
    return service.overview(db, ctx.user.id)


@roadmap_router.post("", status_code=201)
def create(body: CreateIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.create(db, ctx.user.id, body.goal_id, body.hours_per_week)


@roadmap_router.get("/{roadmap_id}")
def detail(roadmap_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.detail(db, ctx.user.id, roadmap_id)


@roadmap_router.patch("/{roadmap_id}")
def settings(
    roadmap_id: uuid.UUID, body: SettingsIn, ctx: CurrentAuth, db: DbSession
) -> dict[str, Any]:
    return service.update_settings(
        db, ctx.user.id, roadmap_id, body.hours_per_week, body.reschedule_from_today
    )


@roadmap_router.delete("/{roadmap_id}", status_code=204)
def delete(
    roadmap_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> Response:
    ledger.record(db, settings, LedgerKind.ROADMAP, ctx.user.id, roadmap_id)
    service.delete(db, ctx.user.id, roadmap_id)
    ledger.file_pending(db, settings)
    return Response(status_code=204)


@roadmap_router.post("/{roadmap_id}/proposals", status_code=201)
def propose(roadmap_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.propose_update(db, ctx.user.id, roadmap_id)


@roadmap_router.post("/{roadmap_id}/versions/{number}/decision")
def decide(
    roadmap_id: uuid.UUID, number: int, body: DecisionIn, ctx: CurrentAuth, db: DbSession
) -> dict[str, Any]:
    return service.decide(db, ctx.user.id, roadmap_id, number, body.decision)


@roadmap_router.put("/tasks/{task_key}/progress")
def progress(task_key: str, body: ProgressIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.set_progress(db, ctx.user.id, task_key, body.status, body.evidence_note)
