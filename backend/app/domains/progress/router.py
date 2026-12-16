"""Progress API: /api/v1/progress."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.domains.auth.deps import CurrentAuth, DbSession
from app.domains.progress import service

progress_router = APIRouter(prefix="/progress", tags=["progress"])


@progress_router.get("")
def overview(ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.overview(db, ctx.user.id)
