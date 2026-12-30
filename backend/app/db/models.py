"""Import every ORM model so Base.metadata is complete (Alembic autogenerate, tests)."""

from app.agents import runs as agent_models
from app.core import jobs as job_models
from app.core import storage as storage_models
from app.domains.admin import models as admin_models
from app.domains.auth import models as auth_models
from app.domains.career import models as career_models
from app.domains.coaching import models as coaching_models
from app.domains.email import models as email_models
from app.domains.interview import models as interview_models
from app.domains.learning import models as learning_models
from app.domains.ops import models as ops_models
from app.domains.privacy import models as privacy_models
from app.domains.profile import models as profile_models
from app.domains.resume import models as resume_models
from app.domains.roadmap import models as roadmap_models
from app.providers import byok as byok_models
from app.providers import guard as provider_models

__all__ = [
    "admin_models",
    "agent_models",
    "auth_models",
    "byok_models",
    "career_models",
    "coaching_models",
    "email_models",
    "interview_models",
    "job_models",
    "learning_models",
    "ops_models",
    "privacy_models",
    "profile_models",
    "provider_models",
    "resume_models",
    "roadmap_models",
    "storage_models",
]
