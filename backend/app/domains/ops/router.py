"""/api/v1/status (public), /api/v1/notifications, /api/v1/admin/incidents, maintenance guard."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import AppError
from app.domains.admin import service as admin_service
from app.domains.admin.models import Permission
from app.domains.admin.router import need
from app.domains.auth.deps import AuthContext, CurrentAuth, DbSession, optional_auth
from app.domains.ops import service
from app.domains.ops.models import Feature, IncidentStatus

status_router = APIRouter(tags=["status"])
notifications_router = APIRouter(prefix="/notifications", tags=["notifications"])
incidents_router = APIRouter(prefix="/admin/incidents", tags=["admin"])

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
# Still allowed while ULTRON is in maintenance: signing in and out, password confirmation and
# everything administrators need to end the maintenance.
MAINTENANCE_ALLOWED = (
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/account/reauth",
    "/api/v1/admin/",
)


def maintenance_guard(
    request: Request,
    db: DbSession,
    ctx: Annotated[AuthContext | None, Depends(optional_auth)],
) -> None:
    if request.method not in UNSAFE:
        return
    if request.url.path.startswith(MAINTENANCE_ALLOWED):
        return
    if not service.maintenance_active(db):
        return
    if ctx is not None and admin_service.permissions_of(db, ctx.user):
        return
    raise AppError(
        503,
        "maintenance",
        "ULTRON is under maintenance. You can read your data; changes are paused for now.",
    )


@status_router.get("/status")
def public_status(db: DbSession) -> dict[str, Any]:
    """Service notices for everyone, signed in or not. Contains no personal data."""
    return service.status(db)


class PrefsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categories: dict[str, bool] = Field(default_factory=dict)
    browser: bool = False
    quiet_hours: dict[str, str] | None = None


class DismissIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: Annotated[list[Annotated[str, Field(max_length=160)]], Field(min_length=1, max_length=50)]


@notifications_router.get("")
def list_notifications(ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.notices(db, ctx.user.id, ctx.session.id)


@notifications_router.post("/dismiss")
def dismiss(body: DismissIn, ctx: CurrentAuth, db: DbSession) -> dict[str, int]:
    return {"dismissed": service.dismiss(db, ctx.user.id, body.ids)}


@notifications_router.put("/preferences")
def set_prefs(body: PrefsIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.prefs_set(db, ctx.user.id, body.categories, body.browser, body.quiet_hours)


Message = Annotated[str, Field(min_length=5, max_length=300)]


class IncidentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feature: Feature
    status: IncidentStatus
    message: Message


class IncidentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: IncidentStatus | None = None
    message: Message | None = None
    action: Literal["update", "resolve"] = "update"


@incidents_router.get("")
def incidents(
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.SYSTEM_READ))],
    page: Annotated[int, Query(ge=0, le=1000)] = 0,
) -> list[dict[str, Any]]:
    return service.list_incidents(db, page)


@incidents_router.post("", status_code=201)
def open_incident(
    body: IncidentIn,
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.INCIDENTS_MANAGE))],
) -> dict[str, Any]:
    return service.open_incident(db, str(ctx.user.id), body.feature, body.status, body.message)


@incidents_router.patch("/{incident_id}")
def update_incident(
    incident_id: uuid.UUID,
    body: IncidentPatch,
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.INCIDENTS_MANAGE))],
) -> dict[str, Any]:
    return service.update_incident(
        db,
        str(ctx.user.id),
        incident_id,
        status_=body.status,
        message=body.message,
        resolve=body.action == "resolve",
    )
