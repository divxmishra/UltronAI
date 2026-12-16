"""Admin Console API (/api/v1/admin/*) and user feedback (/api/v1/feedback)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import AppError
from app.domains.admin import service
from app.domains.admin.models import SENSITIVE, Permission
from app.domains.auth import service as auth_service
from app.domains.auth.deps import AppSettings, AuthContext, CurrentAuth, DbSession, require_auth

admin_router = APIRouter(prefix="/admin", tags=["admin"])
feedback_router = APIRouter(prefix="/feedback", tags=["feedback"])

Page = Annotated[int, Query(ge=0, le=1000)]
Reason = Annotated[str, Field(min_length=3, max_length=300)]


def need(perm: Permission) -> Callable[..., AuthContext]:
    """Server-side permission check. Non-admins get 404 so the console's existence isn't
    advertised; admins missing a permission get 403. Sensitive permissions also need a recent
    password confirmation."""

    def dep(
        ctx: Annotated[AuthContext, Depends(require_auth)], db: DbSession, settings: AppSettings
    ) -> AuthContext:
        perms = service.permissions_of(db, ctx.user)
        if not perms:
            raise AppError(404, "not_found", "Not found.")
        if perm.value not in perms:
            raise AppError(403, "forbidden", "You don't have permission for this.")
        if perm in SENSITIVE and not auth_service.has_recent_reauth(settings, ctx.session):
            raise AppError(403, "reauth_required", "Please confirm your password to continue.")
        return ctx

    return dep


def any_admin(ctx: Annotated[AuthContext, Depends(require_auth)], db: DbSession) -> AuthContext:
    if not service.permissions_of(db, ctx.user):
        raise AppError(404, "not_found", "Not found.")
    return ctx


Admin = Annotated[AuthContext, Depends(any_admin)]


class ReasonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Reason


class ProviderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    disabled: bool
    reason: Reason


class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["pause", "resume", "disable"]
    reason: Reason


class IssueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "in_progress", "resolved", "closed"]
    admin_note: Annotated[str | None, Field(max_length=2000)] = None


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["bug", "idea", "content", "account", "other"]
    message: Annotated[str, Field(min_length=5, max_length=2000)]
    route: Annotated[str | None, Field(max_length=120, pattern=r"^#?/[A-Za-z0-9/_-]*$")] = None
    app_version: Annotated[str | None, Field(max_length=20)] = None
    request_id: Annotated[str | None, Field(max_length=64, pattern=r"^[A-Za-z0-9-]+$")] = None


@admin_router.get("/me")
def me(ctx: Admin, db: DbSession, settings: AppSettings) -> dict[str, Any]:
    return {
        "permissions": sorted(service.permissions_of(db, ctx.user)),
        "reauthenticated": auth_service.has_recent_reauth(settings, ctx.session),
    }


@admin_router.get("/overview")
def overview(ctx: Admin, db: DbSession) -> dict[str, Any]:
    return service.overview(db)


@admin_router.get("/users")
def users(
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.USERS_READ))],
    q: Annotated[str | None, Query(max_length=120)] = None,
    status: Annotated[Literal["active", "restricted"] | None, Query()] = None,
    page: Page = 0,
) -> dict[str, Any]:
    return service.list_users(db, q, status, page)


@admin_router.get("/users/{user_id}")
def user(
    user_id: uuid.UUID,
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.USERS_READ))],
) -> dict[str, Any]:
    return service.user_detail(db, user_id)


@admin_router.post("/users/{user_id}/restrict")
def restrict(
    user_id: uuid.UUID,
    body: ReasonIn,
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.USERS_RESTRICT))],
) -> dict[str, Any]:
    return service.set_restriction(db, ctx.user, user_id, True, body.reason)


@admin_router.post("/users/{user_id}/unrestrict")
def unrestrict(
    user_id: uuid.UUID,
    body: ReasonIn,
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.USERS_RESTRICT))],
) -> dict[str, Any]:
    return service.set_restriction(db, ctx.user, user_id, False, body.reason)


@admin_router.get("/providers")
def providers(
    db: DbSession, ctx: Annotated[AuthContext, Depends(need(Permission.PROVIDERS_READ))]
) -> list[dict[str, Any]]:
    return service.providers(db)


@admin_router.post("/providers/{provider_id}")
def provider(
    provider_id: str,
    body: ProviderIn,
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.PROVIDERS_MANAGE))],
) -> list[dict[str, Any]]:
    return service.set_provider(db, ctx.user, provider_id, body.disabled, body.reason)


@admin_router.get("/sources")
def sources(
    db: DbSession, ctx: Annotated[AuthContext, Depends(need(Permission.SOURCES_READ))]
) -> list[dict[str, Any]]:
    return service.sources(db)


@admin_router.post("/sources/{source_id}")
def source(
    source_id: uuid.UUID,
    body: SourceIn,
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.SOURCES_MANAGE))],
) -> list[dict[str, Any]]:
    return service.set_source(db, ctx.user, source_id, body.action, body.reason)


@admin_router.get("/security")
def security(
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.SECURITY_READ))],
    type: Annotated[str | None, Query(max_length=64)] = None,
    page: Page = 0,
) -> list[dict[str, Any]]:
    return service.security_events(db, type, page)


@admin_router.get("/system")
def system(
    db: DbSession,
    settings: AppSettings,
    ctx: Annotated[AuthContext, Depends(need(Permission.SYSTEM_READ))],
) -> dict[str, Any]:
    return service.system(db, settings)


@admin_router.get("/audit")
def audit(
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.AUDIT_READ))],
    action: Annotated[str | None, Query(max_length=48)] = None,
    target_id: Annotated[str | None, Query(max_length=64)] = None,
    page: Page = 0,
) -> dict[str, Any]:
    return service.audit_list(db, action, target_id, page)


@admin_router.get("/feedback")
def feedback_list(
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.SUPPORT_MANAGE))],
    status: Annotated[Literal["open", "in_progress", "resolved", "closed"] | None, Query()] = None,
    page: Page = 0,
) -> list[dict[str, Any]]:
    return service.list_feedback(db, status, page)


@admin_router.patch("/feedback/{issue_id}")
def feedback_update(
    issue_id: uuid.UUID,
    body: IssueIn,
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(need(Permission.SUPPORT_MANAGE))],
) -> dict[str, Any]:
    return service.update_feedback(db, ctx.user, issue_id, body.status, body.admin_note)


@feedback_router.post("", status_code=201)
def submit(body: FeedbackIn, ctx: CurrentAuth, db: DbSession) -> dict[str, Any]:
    diag = {
        k: v
        for k, v in {
            "route": body.route,
            "app_version": body.app_version,
            "request_id": body.request_id,
        }.items()
        if v
    }
    return service.submit_feedback(db, ctx.user.id, body.category, body.message, diag)


@feedback_router.get("")
def mine(ctx: CurrentAuth, db: DbSession) -> list[dict[str, Any]]:
    return service.my_feedback(db, ctx.user.id)
