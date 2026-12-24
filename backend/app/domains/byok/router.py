"""Own provider keys (BYOK): /api/v1/account/provider-keys.

Adding or removing a key needs a recent sign-in confirmation. The key is write-only: no
response ever contains it.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import AppError
from app.domains.auth.deps import (
    AppSettings,
    AuthContext,
    CurrentAuth,
    DbSession,
    require_recent_reauth,
)
from app.domains.auth.service import record_event
from app.providers import byok

byok_router = APIRouter(prefix="/account/provider-keys", tags=["account"])
RecentAuth = Annotated[AuthContext, Depends(require_recent_reauth)]
ProviderId = Literal["groq"]


class KeyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: Annotated[str, Field(min_length=1, max_length=byok.MAX_KEY_LEN)]
    # The user confirms they understand which features will send data on their key.
    consent: Literal[True]


def _err(exc: byok.ByokError) -> AppError:
    status = 503 if exc.code == "byok_unavailable" else 422
    return AppError(status, exc.code, exc.message)


@byok_router.get("")
def list_keys(ctx: CurrentAuth, db: DbSession, settings: AppSettings) -> dict[str, Any]:
    return byok.list_keys(db, settings, ctx.user.id)


@byok_router.put("/{provider_id}")
def save_key(
    provider_id: ProviderId, body: KeyIn, ctx: RecentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    try:
        byok.save_key(db, settings, ctx.user.id, provider_id, body.api_key)
    except byok.ByokError as exc:
        raise _err(exc) from None
    record_event(db, "byok_key_saved", user_id=ctx.user.id, provider=provider_id)
    db.commit()
    return byok.list_keys(db, settings, ctx.user.id)


@byok_router.delete("/{provider_id}")
def delete_key(
    provider_id: ProviderId, ctx: RecentAuth, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    if not byok.delete_key(db, settings, ctx.user.id, provider_id):
        raise AppError(404, "not_found", "No key is saved for this service.")
    record_event(db, "byok_key_removed", user_id=ctx.user.id, provider=provider_id)
    db.commit()
    return byok.list_keys(db, settings, ctx.user.id)
