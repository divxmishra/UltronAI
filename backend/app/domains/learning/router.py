"""Learning Hub API: /api/v1/learning/*."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.core.documents import KINDS
from app.domains.auth.deps import AppSettings, CurrentAuth, DbSession
from app.domains.learning import service, study
from app.domains.privacy import ledger
from app.domains.privacy.models import LedgerKind

learning_router = APIRouter(prefix="/learning", tags=["learning"])


class RenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, Field(min_length=1, max_length=200)]


class SearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, Field(min_length=1, max_length=500)]
    document_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=service.MAX_SELECTED)]


@learning_router.get("/documents")
def list_documents(ctx: CurrentAuth, db: DbSession) -> list[dict[str, Any]]:
    return service.list_documents(db, ctx.user.id)


@learning_router.post("/documents", status_code=202)
async def upload(
    ctx: CurrentAuth,
    db: DbSession,
    settings: AppSettings,
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form(max_length=200)] = None,
) -> dict[str, Any]:
    # Read at most limit+1 bytes so oversized uploads are rejected without buffering them.
    data = await file.read(settings.max_document_bytes + 1)
    doc = service.upload(db, settings, ctx.user.id, data, file.filename, title)
    return service.doc_out(doc)


@learning_router.get("/documents/{doc_id}")
def get_document(doc_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.get_document(db, ctx.user.id, doc_id)


@learning_router.patch("/documents/{doc_id}")
def rename(doc_id: uuid.UUID, body: RenameIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.rename(db, ctx.user.id, doc_id, body.title)


@learning_router.post("/documents/{doc_id}/retry")
def retry(doc_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.retry(db, ctx.user.id, doc_id)


@learning_router.delete("/documents/{doc_id}")
def delete(
    doc_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    ledger.record(db, settings, LedgerKind.LEARNING_DOCUMENT, ctx.user.id, doc_id)
    out = service.delete_document(db, ctx.user.id, doc_id)
    ledger.file_pending(db, settings)
    return out


@learning_router.get("/documents/{doc_id}/file")
def download(doc_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> Response:
    d, data = service.read_file(db, ctx.user.id, doc_id)
    return Response(
        content=data,
        media_type=KINDS.get(d.kind, "application/octet-stream"),
        headers={
            "Content-Disposition": f'attachment; filename="{d.filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@learning_router.get("/documents/{doc_id}/passages/{ordinal}")
def passage(
    doc_id: uuid.UUID,
    ordinal: int,
    ctx: CurrentAuth,
    db: DbSession,
    context: int = Query(1, ge=0, le=3),
) -> dict[str, Any]:
    return service.passage(db, ctx.user.id, doc_id, ordinal, context)


@learning_router.post("/search")
def search(body: SearchIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.search(db, ctx.user.id, body.question, body.document_ids)


@learning_router.get("/history")
def history(ctx: CurrentAuth, db: DbSession) -> list[dict[str, Any]]:
    return service.history(db, ctx.user.id)


@learning_router.delete("/history")
def clear_history(ctx: CurrentAuth, db: DbSession, settings: AppSettings) -> dict[str, int]:
    ledger.record(db, settings, LedgerKind.LEARNING_HISTORY, ctx.user.id, ctx.user.id)
    removed = service.clear_history(db, ctx.user.id)
    ledger.file_pending(db, settings)
    return {"removed": removed}


# ── summaries, quizzes, weak topics (need an approved AI provider) ────────────────────────


class SummaryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=study.MAX_SELECTED)]
    length: study.Length = "concise"


class QuizIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=study.MAX_SELECTED)]
    count: Annotated[int, Field(ge=3, le=10)] = 5
    difficulty: study.Difficulty = "medium"
    question_type: study.QuestionType = "multiple_choice"


class AnswersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: Annotated[list[Annotated[int, Field(ge=0, le=9)] | None], Field(max_length=20)]


@learning_router.get("/ai")
def ai_status(ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return study.ai_status(db=db, user_id=ctx.user.id)


@learning_router.post("/summaries")
def summarize(body: SummaryIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return study.summarize(db, ctx.user.id, body.document_ids, body.length)


@learning_router.get("/quizzes")
def list_quizzes(ctx: CurrentAuth, db: DbSession) -> list[dict[str, Any]]:
    return study.list_quizzes(db, ctx.user.id)


@learning_router.post("/quizzes", status_code=201)
def create_quiz(body: QuizIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return study.create_quiz(
        db, ctx.user.id, body.document_ids, body.count, body.difficulty, body.question_type
    )


@learning_router.get("/quizzes/{quiz_id}")
def get_quiz(quiz_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return study.get_quiz(db, ctx.user.id, quiz_id)


@learning_router.post("/quizzes/{quiz_id}/attempts")
def submit(quiz_id: uuid.UUID, body: AnswersIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return study.submit(db, ctx.user.id, quiz_id, body.answers)


@learning_router.delete("/quizzes/{quiz_id}")
def delete_quiz(
    quiz_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    ledger.record(db, settings, LedgerKind.LEARNING_QUIZ, ctx.user.id, quiz_id)
    out = study.delete_quiz(db, ctx.user.id, quiz_id)
    ledger.file_pending(db, settings)
    return out


@learning_router.get("/weak-topics")
def weak_topics(ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return study.weak_topics(db, ctx.user.id)
