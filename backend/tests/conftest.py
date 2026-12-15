from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Environment, Settings, get_settings
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    base = get_settings()
    return Settings(
        environment=Environment.TEST,
        database_url=base.database_url,
        allowed_hosts=["testserver", "localhost", "127.0.0.1"],
        secret_key="test-secret-key-that-is-long-enough-123456",  # type: ignore[arg-type]
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        yield c


def _database_reachable() -> bool:
    from app.db.session import check_database

    try:
        check_database()
    except Exception:
        return False
    return True


@pytest.fixture(scope="session")
def require_database() -> None:
    if not _database_reachable():
        pytest.skip(
            "BLOCKED: local PostgreSQL not reachable (docker compose -f compose.dev.yml up -d db)"
        )
