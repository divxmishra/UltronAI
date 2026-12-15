"""Import every ORM model so Base.metadata is complete (Alembic autogenerate, tests)."""

from app.domains.auth import models as auth_models
from app.domains.email import models as email_models

__all__ = ["auth_models", "email_models"]
