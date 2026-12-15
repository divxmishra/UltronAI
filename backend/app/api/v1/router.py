from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1 import health
from app.domains.auth.deps import csrf_protect
from app.domains.auth.router import account_router, auth_router

# CSRF protection applies to every state-changing /api/v1 request.
api_router = APIRouter(prefix="/api/v1", dependencies=[Depends(csrf_protect)])
api_router.include_router(health.router)
api_router.include_router(auth_router)
api_router.include_router(account_router)
