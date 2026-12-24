from __future__ import annotations

import os
import re
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import Environment, Settings, get_settings
from app.providers.email_smtp import OutgoingEmail

TEST_DB_NAME = "ultron_test"
_DB_READY = False

# Tests never use a real AI key, even when the developer's .env has one. Environment
# variables take precedence over .env in pydantic-settings.
os.environ["ULTRON_GROQ_API_KEY"] = ""
os.environ["ULTRON_SECRETS_KEY"] = ""
os.environ["ULTRON_GOOGLE_CLIENT_ID"] = ""
os.environ["ULTRON_GOOGLE_CLIENT_SECRET"] = ""
get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _no_real_provider_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly if any test tries to reach a real AI provider over the network."""
    from app.providers import llm

    def blocked(*args: object, **kwargs: object) -> None:
        raise AssertionError("tests must not call a real provider; mock the transport")

    monkeypatch.setattr(llm.urllib.request, "urlopen", blocked)  # also covers Google sign-in


def pytest_configure(config: pytest.Config) -> None:
    """Point the whole test run at a dedicated, freshly migrated database."""
    global _DB_READY
    base_url = get_settings().database_url.get_secret_value()
    if not base_url:
        return
    url = make_url(base_url)
    try:
        admin = create_engine(
            url, isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 3}
        )
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB_NAME}
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
        admin.dispose()
    except Exception:
        return  # integration tests will skip as BLOCKED
    test_url = url.set(database=TEST_DB_NAME).render_as_string(hide_password=False)
    os.environ["ULTRON_DATABASE_URL"] = test_url
    get_settings.cache_clear()
    from app.db import session as db_session

    db_session.get_engine.cache_clear()
    db_session._session_factory.cache_clear()

    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    _DB_READY = True


@pytest.fixture(scope="session")
def require_database() -> None:
    if not _DB_READY:
        pytest.skip(
            "BLOCKED: local PostgreSQL not reachable (docker compose -f compose.dev.yml up -d db)"
        )


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    base = get_settings()
    return Settings(
        environment=Environment.TEST,
        ledger_path=tmp_path / "ledger" / "deletion-ledger.jsonl",
        database_url=base.database_url,
        allowed_hosts=["testserver", "localhost", "127.0.0.1"],
        secret_key="test-secret-key-that-is-long-enough-123456",  # type: ignore[arg-type]
        public_base_url="http://testserver",
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture
def clean_db(require_database: None) -> Iterator[None]:
    """Empty every application table after the test."""
    yield
    from app.db.base import Base
    from app.db.models import auth_models  # noqa: F401
    from app.db.session import get_engine

    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))


class Outbox:
    def __init__(self) -> None:
        self.messages: list[OutgoingEmail] = []

    def send(self, message: OutgoingEmail) -> None:
        self.messages.append(message)

    def to(self, address: str) -> list[OutgoingEmail]:
        return [m for m in self.messages if m.to == address]

    def last_token(self, address: str) -> str:
        for m in reversed(self.to(address)):
            found = re.search(r"token=([A-Za-z0-9_\-]+)", m.text)
            if found:
                return found.group(1)
        raise AssertionError(f"no token email for {address}")


@pytest.fixture
def outbox() -> Iterator[Outbox]:
    from app.domains.email import service as email_service

    box = Outbox()
    email_service.set_sender_factory(lambda: box)
    yield box
    email_service.reset_sender_factory()


@pytest.fixture
def scratch_db_url(require_database: None) -> Iterator[str]:
    base = make_url(get_settings().database_url.get_secret_value())
    name = f"ultron_scratch_{uuid.uuid4().hex[:8]}"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield base.set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
