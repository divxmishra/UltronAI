"""Search API: /api/v1/search."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query

from app.domains.auth.deps import CurrentAuth, DbSession
from app.domains.search import service

search_router = APIRouter(prefix="/search", tags=["search"])

Scope = Literal["all", "career", "interview", "learning", "progress", "profile"]


@search_router.get("")
def search(
    ctx: CurrentAuth,
    db: DbSession,
    q: Annotated[str, Query(max_length=200)] = "",
    scope: Scope = "all",
) -> dict[str, Any]:
    return service.search(db, ctx.user.id, q, scope)
