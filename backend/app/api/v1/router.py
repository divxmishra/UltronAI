from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1 import health
from app.domains.auth.deps import csrf_protect
from app.domains.auth.router import account_router, auth_router
from app.domains.career.router import career_router
from app.domains.interview.router import interview_router
from app.domains.learning.router import learning_router
from app.domains.profile.router import goals_router, profile_router
from app.domains.resume.router import resume_router

# CSRF protection applies to every state-changing /api/v1 request.
api_router = APIRouter(prefix="/api/v1", dependencies=[Depends(csrf_protect)])
api_router.include_router(health.router)
api_router.include_router(auth_router)
api_router.include_router(account_router)
api_router.include_router(profile_router)
api_router.include_router(goals_router)
api_router.include_router(career_router)
api_router.include_router(resume_router)
api_router.include_router(interview_router)
api_router.include_router(learning_router)
