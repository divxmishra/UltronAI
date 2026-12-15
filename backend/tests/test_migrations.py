"""Migrations apply, roll back and re-apply cleanly on a scratch database."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.fixture
def scratch_db_url(require_database: None) -> Iterator[str]:
    base = make_url(get_settings().database_url.get_secret_value())
    name = f"ultron_migtest_{uuid.uuid4().hex[:8]}"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield base.set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _cfg(url: str) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.cmd_opts = type("Opts", (), {"x": [f"url={url}"]})()  # type: ignore[assignment]
    return cfg


def _has_vector(url: str) -> bool:
    eng = create_engine(url)
    try:
        with eng.connect() as conn:
            return bool(
                conn.execute(text("SELECT 1 FROM pg_extension WHERE extname='vector'")).scalar()
            )
    finally:
        eng.dispose()


@pytest.mark.integration
def test_upgrade_downgrade_upgrade(scratch_db_url: str) -> None:
    cfg = _cfg(scratch_db_url)
    command.upgrade(cfg, "head")
    assert _has_vector(scratch_db_url)
    command.downgrade(cfg, "base")
    assert not _has_vector(scratch_db_url)
    command.upgrade(cfg, "head")
    assert _has_vector(scratch_db_url)
