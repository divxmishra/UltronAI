from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1 import health
from app.domains.admin.router import admin_router, feedback_router
from app.domains.auth.deps import csrf_protect
from app.domains.auth.router import account_router, auth_router
from app.domains.byok.router import byok_router
from app.domains.career.router import career_router
from app.domains.coaching.router import coaching_router
from app.domains.interview.router import interview_router
from app.domains.learning.router import learning_router
from app.domains.ops.router import (
    incidents_router,
    maintenance_guard,
    notifications_router,
    status_router,
)
from app.domains.privacy.router import privacy_router
from app.domains.profile.router import goals_router, profile_router
from app.domains.progress.router import progress_router
from app.domains.resume.router import resume_router
from app.domains.roadmap.router import roadmap_router
from app.domains.search.router import search_router

# CSRF protection applies to every state-changing /api/v1 request.
api_router = APIRouter(
    prefix="/api/v1", dependencies=[Depends(csrf_protect), Depends(maintenance_guard)]
)
api_router.include_router(health.router)
api_router.include_router(auth_router)
api_router.include_router(account_router)
api_router.include_router(byok_router)
api_router.include_router(privacy_router)
api_router.include_router(profile_router)
api_router.include_router(goals_router)
api_router.include_router(career_router)
api_router.include_router(resume_router)
api_router.include_router(interview_router)
api_router.include_router(learning_router)
api_router.include_router(coaching_router)
api_router.include_router(roadmap_router)
api_router.include_router(progress_router)
api_router.include_router(search_router)
api_router.include_router(feedback_router)
api_router.include_router(admin_router)
api_router.include_router(incidents_router)
api_router.include_router(status_router)
api_router.include_router(notifications_router)
