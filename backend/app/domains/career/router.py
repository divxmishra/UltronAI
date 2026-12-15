"""Career Intelligence API: /api/v1/career/*."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict

from app.domains.auth.deps import CurrentAuth, DbSession
from app.domains.career import service

career_router = APIRouter(prefix="/career", tags=["career"])


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["relevant", "not_relevant", "hide_company", "hide_role"]


class SaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["interested", "applied", "interviewing", "rejected", "offer"] = "interested"


@career_router.get("/overview")
def overview(ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.overview(db, ctx.user.id)


@career_router.get("/roles")
def roles(ctx: CurrentAuth) -> list[dict[str, Any]]:
    return service.catalogue_roles()


@career_router.get("/roles/{slug}/fit")
def role_fit(slug: str, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.role_fit(db, ctx.user.id, slug)


@career_router.get("/jobs")
def jobs(
    ctx: CurrentAuth,
    db: DbSession,
    min_score: int = Query(0, ge=0, le=100),
    limit: int = Query(50, ge=1, le=100),
) -> dict[str, Any]:
    return service.list_jobs(db, ctx.user.id, min_score=min_score, limit=limit)


@career_router.post("/jobs/{job_id}/feedback", status_code=204)
def feedback(job_id: uuid.UUID, body: FeedbackIn, ctx: CurrentAuth, db: DbSession) -> Response:
    service.add_feedback(db, ctx.user.id, job_id, body.kind)
    return Response(status_code=204)


@career_router.get("/saved")
def saved(ctx: CurrentAuth, db: DbSession) -> list[dict[str, Any]]:
    return service.saved_jobs(db, ctx.user.id)


@career_router.put("/saved/{job_id}", status_code=204)
def save(job_id: uuid.UUID, body: SaveIn, ctx: CurrentAuth, db: DbSession) -> Response:
    service.save_job(db, ctx.user.id, job_id, body.status)
    return Response(status_code=204)


@career_router.delete("/saved/{job_id}", status_code=204)
def unsave(job_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> Response:
    service.unsave_job(db, ctx.user.id, job_id)
    return Response(status_code=204)
