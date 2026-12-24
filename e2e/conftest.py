"""E2E harness: starts the real app with uvicorn and drives an installed browser.

Uses the system Microsoft Edge by default (no Playwright browser download).
Override with ULTRON_E2E_CHANNEL=chrome. Run: .venv\\Scripts\\python -m pytest e2e
"""

from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "e2e" / "artifacts"
E2E_DB = "ultron_e2e"
MAILPIT = os.environ.get("ULTRON_E2E_MAILPIT", "http://127.0.0.1:8025")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _fresh_database() -> str:
    """Drop/recreate a dedicated E2E database and migrate it. Never touches dev data."""
    sys.path.insert(0, str(ROOT / "backend"))
    from app.core.config import get_settings

    base = get_settings().database_url.get_secret_value()
    if not base:
        pytest.skip("BLOCKED: ULTRON_DATABASE_URL not configured")
    url = make_url(base)
    admin = create_engine(url, isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 3})
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{E2E_DB}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{E2E_DB}"'))
    except Exception:
        pytest.skip("BLOCKED: local PostgreSQL not reachable")
    finally:
        admin.dispose()
    e2e_url = url.set(database=E2E_DB).render_as_string(hide_password=False)
    subprocess.run(  # noqa: S603 — fixed argv
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "backend/alembic.ini",
            "-x",
            f"url={e2e_url}",
            "upgrade",
            "head",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return e2e_url


_E2E: dict[str, str] = {}


def admin_cli(*args: str) -> None:
    """Run the local admin tool against the E2E database (no web route can grant admin)."""
    subprocess.run(  # noqa: S603 — fixed argv
        [sys.executable, "-m", "app.domains.admin.cli", *args],
        cwd=ROOT / "backend",
        env={**os.environ, "ULTRON_DATABASE_URL": _E2E["url"]},
        check=True,
        capture_output=True,
    )


@pytest.fixture(scope="session")
def base_url() -> Iterator[str]:
    port = _free_port()
    _E2E["url"] = _fresh_database()
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "ULTRON_ENVIRONMENT": "test",
        "ULTRON_LOG_LEVEL": "WARNING",
        "ULTRON_GROQ_API_KEY": "",  # e2e never calls a real AI provider
        "ULTRON_GOOGLE_CLIENT_ID": "",  # nor real Google sign-in
        "ULTRON_GOOGLE_CLIENT_SECRET": "",
        # A throwaway per-run value so the optional own-key (BYOK) settings can be exercised.
        "ULTRON_SECRETS_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
        "ULTRON_DATABASE_URL": _E2E["url"],
        "ULTRON_PUBLIC_BASE_URL": f"http://127.0.0.1:{port}",
        "ULTRON_RATE_LIMIT_SCALE": "50",  # many sign-ups from 127.0.0.1 in one run
        "ULTRON_STORAGE_DIR": str(ARTIFACTS / "storage"),
        "ULTRON_LEDGER_PATH": str(ARTIFACTS / "ledger" / "deletion-ledger.jsonl"),
    }
    server_log = open(ARTIFACTS / "server.log", "wb")  # noqa: SIM115 — closed at teardown
    proc = subprocess.Popen(  # noqa: S603 — fixed argv, no shell
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--app-dir",
            "backend",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        env=env,
        stdout=server_log,
        stderr=server_log,
    )
    # Background worker (resume extraction etc.), same environment.
    worker_log = open(ARTIFACTS / "worker.log", "wb")  # noqa: SIM115 — closed at teardown
    worker = subprocess.Popen(
        [sys.executable, "-m", "app.worker"],
        cwd=ROOT / "backend",
        env=env,
        stdout=worker_log,
        stderr=worker_log,
    )
    url = f"http://127.0.0.1:{port}"
    # Startup can take over 30 s on a busy 8 GB laptop; this only bounds the wait.
    deadline = time.monotonic() + float(os.environ.get("ULTRON_E2E_START_TIMEOUT", "90"))
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/api/v1/health/live", timeout=1):  # noqa: S310
                break
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError("server exited early; see e2e/artifacts/server.log") from None
            time.sleep(0.2)
    else:
        proc.kill()
        raise RuntimeError("server did not start")
    yield url
    for p in (worker, proc):
        p.terminate()
        p.wait(timeout=10)
    server_log.close()
    worker_log.close()


class Mailpit:
    """Reads messages captured by the local Mailpit container (compose profile `mail`)."""

    def _get(self, path: str) -> dict:  # type: ignore[type-arg]
        with urllib.request.urlopen(f"{MAILPIT}{path}", timeout=5) as r:  # noqa: S310 — local
            return json.loads(r.read())

    def latest_link(self, to: str, route: str, timeout: float = 15) -> str:
        deadline = time.monotonic() + timeout
        query = urllib.parse.quote(f"to:{to}")
        while time.monotonic() < deadline:
            msgs = self._get(f"/api/v1/search?query={query}").get("messages", [])
            for summary in msgs:  # newest first
                body = self._get(f"/api/v1/message/{summary['ID']}").get("Text", "")
                found = re.search(rf"(http\S+/app/#/{route}\?token=[A-Za-z0-9_\-]+)", body)
                if found:
                    return found.group(1)
            time.sleep(0.3)
        raise AssertionError(f"no {route} email for {to}")


@pytest.fixture(scope="session")
def mailpit() -> Mailpit:
    try:
        urllib.request.urlopen(f"{MAILPIT}/api/v1/messages", timeout=2)  # noqa: S310
    except OSError:
        pytest.skip(
            "BLOCKED: Mailpit not running (docker compose -f compose.dev.yml --profile mail up -d)"
        )
    return Mailpit()


@pytest.fixture(scope="session")
def pw() -> Iterator[Playwright]:
    """One Playwright driver for the whole run; a second sync driver can't start alongside it."""
    with sync_playwright() as p:
        yield p


@pytest.fixture(scope="session")
def browser(pw: Playwright) -> Iterator[Browser]:
    channel = os.environ.get("ULTRON_E2E_CHANNEL", "msedge")
    b = pw.chromium.launch(channel=channel, headless=True)
    yield b
    b.close()


@pytest.fixture
def page(browser: Browser) -> Iterator[Page]:
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    pg = ctx.new_page()
    yield pg
    ctx.close()


@pytest.fixture(scope="session")
def artifacts() -> Path:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    return ARTIFACTS


@pytest.fixture
def ctx(browser: Browser) -> Iterator[BrowserContext]:
    c = browser.new_context(viewport={"width": 1366, "height": 860})
    yield c
    c.close()
