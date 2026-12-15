"""Database engine and session management (SQLAlchemy 2.x, synchronous, psycopg 3).

Synchronous sessions run in FastAPI's threadpool. See docs/decisions/0003-data-access-layer.md
for why async was not chosen (Windows event-loop incompatibility of async psycopg).
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


class DatabaseNotConfiguredError(RuntimeError):
    pass


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url.get_secret_value()
    if not url:
        raise DatabaseNotConfiguredError("ULTRON_DATABASE_URL is not set")
    return create_engine(
        url,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"connect_timeout": 3, "application_name": "ultron-api"},
    )


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def new_session() -> Session:
    """A standalone session for background work (caller closes it, e.g. `with new_session()`)."""
    return _session_factory()()


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    session = _session_factory()()
    try:
        yield session
    finally:
        session.close()


def check_database() -> dict[str, bool]:
    """Readiness probe. Returns booleans only — never connection strings or errors."""
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))
        has_vector = bool(
            conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()
        )
    return {"database": True, "pgvector": has_vector}
