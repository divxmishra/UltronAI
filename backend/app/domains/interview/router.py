"""Interview Studio API: /api/v1/interviews/*."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domains.auth.deps import AppSettings, CurrentAuth, DbSession
from app.domains.interview import service
from app.domains.privacy import ledger
from app.domains.privacy.models import LedgerKind

interview_router = APIRouter(prefix="/interviews", tags=["interviews"])


class SessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal_id: uuid.UUID | None = None
    role_title: str | None = Field(None, max_length=160)
    kind: Literal["hr", "technical", "project", "behavioral", "mixed", "custom"]
    difficulty: int = Field(2, ge=1, le=3)
    duration_minutes: Literal[5, 10, 15, 30, 45] = 15
    language: Literal["en", "hi", "hinglish"] = "en"
    mode: Literal["text", "voice"] = "text"  # preferred input; switchable at any time
    strict: bool = True
    max_followups: int = Field(1, ge=0, le=2)
    topics: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("topics")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        out = []
        for t in v:
            t = t.strip()
            if not t or len(t) > 60:
                raise ValueError("Topics must be 1 to 60 characters.")
            out.append(t)
        return out


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_event_id: str = Field(..., min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    type: Literal["start", "pause", "resume", "interrupt", "answer", "skip", "end", "abandon"]
    question_index: int | None = Field(None, ge=0, le=100)
    text: str | None = Field(None, max_length=20000)
    confirm: bool = False
    # For answers: how this text was produced. Voice = on-device speech recognition,
    # corrected by the user before submitting. Confidence is the recogniser's 0..1 average.
    input_mode: Literal["text", "voice"] = "text"
    stt_confidence: float | None = Field(None, ge=0, le=1)


class DraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_index: int = Field(..., ge=0, le=100)
    text: str = Field("", max_length=20000)


class DisputeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    turn_index: int = Field(..., ge=0, le=100)
    note: str = Field(..., min_length=3, max_length=2000)


@interview_router.get("/options")
def options(ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.setup_options(db, ctx.user.id)


@interview_router.get("")
def list_sessions(ctx: CurrentAuth, db: DbSession, settings: AppSettings) -> list[dict[str, Any]]:
    return service.list_sessions(db, ctx.user.id, settings)


@interview_router.get("/active")
def active(ctx: CurrentAuth, db: DbSession, settings: AppSettings) -> dict[str, Any]:
    return {"session": service.active_session(db, ctx.user.id, settings)}


@interview_router.post("", status_code=201)
def create(
    body: SessionIn, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    s = service.create_session(db, ctx.user.id, body)
    return service.view(db, s, settings)


@interview_router.get("/{session_id}")
def get(
    session_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    s = service.load(db, ctx.user.id, session_id, settings)
    return service.view(db, s, settings)


@interview_router.post("/{session_id}/events")
def event(
    session_id: uuid.UUID, body: EventIn, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    s, outcome = service.apply_event(db, ctx.user.id, session_id, body, settings)
    return service.view(db, s, settings, outcome)


@interview_router.post("/{session_id}/heartbeat")
def heartbeat(
    session_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    s = service.heartbeat(db, ctx.user.id, session_id, settings)
    return {"state": s.state, "version": s.version}


@interview_router.put("/{session_id}/draft", status_code=204)
def draft(
    session_id: uuid.UUID, body: DraftIn, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> Response:
    service.save_draft(db, ctx.user.id, session_id, body.question_index, body.text, settings)
    return Response(status_code=204)


@interview_router.delete("/{session_id}", status_code=204)
def delete(
    session_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> Response:
    ledger.record(db, settings, LedgerKind.INTERVIEW_SESSION, ctx.user.id, session_id)
    service.delete_session(db, ctx.user.id, session_id)
    ledger.file_pending(db, settings)
    return Response(status_code=204)


@interview_router.get("/{session_id}/report")
def report(
    session_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    return service.get_report(db, ctx.user.id, session_id, settings)


@interview_router.post("/{session_id}/report/disputes", status_code=201)
def dispute(
    session_id: uuid.UUID, body: DisputeIn, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    return service.add_dispute(db, ctx.user.id, session_id, body.turn_index, body.note, settings)


@interview_router.post("/{session_id}/report/reassess")
def reassess(
    session_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    return service.reassess(db, ctx.user.id, session_id, settings)
