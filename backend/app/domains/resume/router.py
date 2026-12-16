"""Resume API: /api/v1/resumes/*."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.core.documents import KINDS
from app.domains.auth.deps import AppSettings, CurrentAuth, DbSession
from app.domains.privacy import ledger
from app.domains.privacy.models import LedgerKind
from app.domains.resume import service

resume_router = APIRouter(prefix="/resumes", tags=["resumes"])


class VersionOut(BaseModel):
    id: uuid.UUID
    version: int
    filename: str
    kind: str
    size_bytes: int
    status: str
    error_code: str | None
    error_message: str | None
    extractor: str | None
    proposals_created: int
    created_at: datetime
    processed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class ResumeOut(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    versions: list[VersionOut]


class RenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, Field(min_length=1, max_length=120)]


async def _read(file: UploadFile, limit: int) -> bytes:
    # Read at most limit+1 bytes so oversized uploads are rejected without buffering them.
    return await file.read(limit + 1)


@resume_router.get("", response_model=list[ResumeOut])
def list_resumes(ctx: CurrentAuth, db: DbSession) -> Any:
    return [
        ResumeOut(
            id=item["resume"].id,
            title=item["resume"].title,
            created_at=item["resume"].created_at,
            versions=[VersionOut.model_validate(v) for v in item["versions"]],
        )
        for item in service.list_resumes(db, ctx.user.id)
    ]


@resume_router.post("", response_model=VersionOut, status_code=202)
async def upload(
    ctx: CurrentAuth,
    db: DbSession,
    settings: AppSettings,
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form(max_length=120)] = None,
    resume_id: Annotated[uuid.UUID | None, Form()] = None,
) -> Any:
    data = await _read(file, settings.max_resume_bytes)
    return service.upload(db, settings, ctx.user.id, data, file.filename, title, resume_id)


@resume_router.get("/versions/{version_id}", response_model=VersionOut)
def version(version_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> Any:
    v = service.get_version(db, ctx.user.id, version_id)
    db.commit()
    return v


@resume_router.post("/versions/{version_id}/retry", response_model=VersionOut)
def retry(version_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> Any:
    return service.retry(db, ctx.user.id, version_id)


@resume_router.get("/versions/{version_id}/file")
def download(
    version_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> Response:
    v, data = service.read_file(db, settings, ctx.user.id, version_id)
    return Response(
        content=data,
        media_type=KINDS.get(v.kind, "application/octet-stream"),
        headers={
            "Content-Disposition": f'attachment; filename="{v.filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@resume_router.patch("/{resume_id}", response_model=ResumeOut)
def rename(resume_id: uuid.UUID, body: RenameIn, ctx: CurrentAuth, db: DbSession) -> Any:
    r = service.rename(db, ctx.user.id, resume_id, body.title)
    return ResumeOut(id=r.id, title=r.title, created_at=r.created_at, versions=[])


@resume_router.delete("/{resume_id}")
def delete(
    resume_id: uuid.UUID, ctx: CurrentAuth, db: DbSession, settings: AppSettings
) -> dict[str, int]:
    ledger.record(db, settings, LedgerKind.RESUME, ctx.user.id, resume_id)
    out = service.delete_resume(db, settings, ctx.user.id, resume_id)
    ledger.file_pending(db, settings)
    return out
