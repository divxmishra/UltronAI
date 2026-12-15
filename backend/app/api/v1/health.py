"""Liveness and readiness probes. Responses contain booleans/status only — no internals."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.logging import get_logger
from app.db.session import check_database

router = APIRouter(prefix="/health", tags=["health"])
log = get_logger(__name__)


class Liveness(BaseModel):
    status: str


class Readiness(BaseModel):
    status: str
    checks: dict[str, bool]


@router.get("/live", response_model=Liveness)
def live() -> Liveness:
    return Liveness(status="ok")


@router.get("/ready", response_model=Readiness, responses={503: {"model": Readiness}})
async def ready() -> Readiness | JSONResponse:
    try:
        checks = await run_in_threadpool(check_database)
    except Exception as exc:
        # Log the category only; connection strings and driver messages can contain secrets.
        log.warning("readiness_db_unavailable", extra={"fields": {"exc_type": type(exc).__name__}})
        body = Readiness(status="unavailable", checks={"database": False, "pgvector": False})
        return JSONResponse(body.model_dump(), status_code=503)
    status = "ok" if all(checks.values()) else "degraded"
    body = Readiness(status=status, checks=checks)
    if status != "ok":
        return JSONResponse(body.model_dump(), status_code=503)
    return body
