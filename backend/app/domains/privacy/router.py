"""/api/v1/account/data, /retention, /exports, /delete (CLAUDE.md §16)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from pydantic import BaseModel, Field

from app.core.errors import AppError
from app.db.session import new_session
from app.domains.auth import service as auth_service
from app.domains.auth.deps import (
    AppSettings,
    AuthContext,
    CurrentAuth,
    DbSession,
    clear_session_cookies,
    require_recent_reauth,
)
from app.domains.email.service import deliver
from app.domains.privacy import ledger, service

privacy_router = APIRouter(prefix="/account", tags=["privacy"])
RecentAuth = Annotated[AuthContext, Depends(require_recent_reauth)]


class RetentionIn(BaseModel):
    interviews_days: int | None = None
    practice_days: int | None = None


class DeleteAccountIn(BaseModel):
    # Required for accounts with a password; Google-only accounts confirm with Google first.
    password: str | None = Field(default=None, min_length=1, max_length=256)
    confirm: str = Field(max_length=32)


@privacy_router.get("/data")
def data_overview(ctx: CurrentAuth, db: DbSession, settings: AppSettings) -> dict[str, Any]:
    return {
        "retention": service.retention_get(db, ctx.user.id),
        "exports": service.list_exports(db, ctx.user.id),
        "deletions": ledger.status(db, ctx.user.id),
        "backup_retention_days": settings.backup_retention_days,
        "export_ttl_hours": settings.export_ttl_hours,
        "inactive_account_months": settings.inactive_account_months,
    }


@privacy_router.put("/retention")
def set_retention(body: RetentionIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    return service.retention_set(db, ctx.user.id, body.interviews_days, body.practice_days)


@privacy_router.post("/exports", status_code=202)
def request_export(ctx: RecentAuth, db: DbSession) -> dict[str, Any]:
    return service.request_export(db, ctx.user.id)


@privacy_router.get("/exports/{export_id}/download")
def download_export(export_id: uuid.UUID, ctx: RecentAuth, db: DbSession) -> Response:
    data, name = service.download_export(db, ctx.user.id, export_id)
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@privacy_router.post("/delete")
def delete_account(
    body: DeleteAccountIn,
    ctx: CurrentAuth,
    db: DbSession,
    settings: AppSettings,
    response: Response,
    background: BackgroundTasks,
) -> dict[str, Any]:
    if body.confirm.strip().upper() != "DELETE":
        raise AppError(
            422,
            "validation_error",
            "Type DELETE to confirm.",
            details=[{"field": "confirm", "message": "Type DELETE to confirm."}],
        )
    if ctx.user.password_hash is None:
        # Google-only account: a recent "confirm with Google" stands in for the password.
        if not auth_service.has_recent_reauth(settings, ctx.session):
            raise AppError(403, "reauth_required", "Confirm with Google to continue.")
    elif body.password is None:
        raise AppError(
            422,
            "validation_error",
            "Enter your password.",
            details=[{"field": "password", "message": "Enter your password."}],
        )
    else:
        # Rate-limited password check; a wrong password changes nothing.
        auth_service.reauthenticate(db, settings, ctx.session, ctx.user, body.password)
    pending = auth_service.account_deleted_email(db, settings, ctx.user)
    service.delete_account(db, settings, ctx.user.id, reason="user")
    clear_session_cookies(response, settings)
    if pending:
        background.add_task(deliver, pending, new_session)
    return {
        "deleted": True,
        "backups_clear_within_days": settings.backup_retention_days,
    }
