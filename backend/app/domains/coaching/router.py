"""Communication practice API: /api/v1/coaching/*."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.domains.auth.deps import AppSettings, CurrentAuth, DbSession
from app.domains.coaching import service
from app.domains.privacy import ledger
from app.domains.privacy.models import LedgerKind

coaching_router = APIRouter(prefix="/coaching", tags=["coaching"])

Mode = Literal[
    "read_aloud", "concise", "structured", "spontaneous", "summarize", "project", "hr", "technical"
]


class AttemptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode
    prompt_id: Annotated[str, Field(min_length=1, max_length=32)]
    text: Annotated[str, Field(min_length=1, max_length=5000)]
    input_mode: Literal["text", "voice"] = "text"
    stt_confidence: Annotated[float | None, Field(ge=0, le=1)] = None
    duration_seconds: Annotated[float | None, Field(gt=0, le=900)] = None


@coaching_router.get("/modes")
def modes(ctx: CurrentAuth) -> dict[str, Any]:
    return service.modes_out()


@coaching_router.post("/attempts", status_code=201)
def create(body: AttemptIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.create_attempt(
        db,
        ctx.user.id,
        mode=body.mode,
        prompt_id=body.prompt_id,
        text=body.text,
        input_mode=body.input_mode,
        stt_confidence=body.stt_confidence,
        duration_seconds=body.duration_seconds,
    )


@coaching_router.get("/attempts")
def list_attempts(
    ctx: CurrentAuth, db: DbSession, mode: Annotated[Mode | None, Query()] = None
) -> list[dict[str, Any]]:
    return service.history(db, ctx.user.id, mode)


@coaching_router.delete("/attempts/{attempt_id}", status_code=204)
def delete_one(
    attempt_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> Response:
    ledger.record(db, settings, LedgerKind.PRACTICE_ATTEMPT, ctx.user.id, attempt_id)
    service.delete_attempt(db, ctx.user.id, attempt_id)
    ledger.file_pending(db, settings)
    return Response(status_code=204)
