"""Start command for a single-container host (Render free web service, decision 0020).

    python -m app.ops.serve          (PYTHONPATH must include ./backend)

1. Fills in the public host name from ``RENDER_EXTERNAL_HOSTNAME`` when ULTRON_ALLOWED_HOSTS /
   ULTRON_PUBLIC_BASE_URL are not set, so the first deploy needs no guessing.
2. Migrates the database to head (Render's free plan has no pre-deploy command).
3. Serves the API on ``$PORT``, trusting forwarded headers: the container is reachable only
   through the platform's proxy, which sets them.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import MutableMapping
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def platform_env(env: MutableMapping[str, str]) -> None:
    host = env.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
    if not host:
        return
    env.setdefault("ULTRON_ALLOWED_HOSTS", host)
    env.setdefault("ULTRON_PUBLIC_BASE_URL", f"https://{host}")


def at_head() -> bool:
    """True when the database is already at the newest migration. Cheap: it reads the
    migration scripts and one row, without importing the application's models."""
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine, pool

    from app.core.config import get_settings

    heads = set(ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini"))).get_heads())
    url = get_settings().database_url.get_secret_value()
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            current = set(MigrationContext.configure(conn).get_current_heads())
    finally:
        engine.dispose()
    return current == heads


def migrate() -> None:
    if at_head():
        return
    # A child process: Alembic's logging setup would otherwise disable the app's loggers,
    # and the migration's memory is returned before the server starts.
    subprocess.run(  # noqa: S603 — fixed interpreter and module, no shell
        [sys.executable, "-m", "alembic", "-c", str(BACKEND / "alembic.ini"), "upgrade", "head"],
        cwd=BACKEND,
        check=True,
    )


def main() -> None:
    platform_env(os.environ)
    migrate()

    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",  # noqa: S104 — inside the container, behind the platform proxy
        port=int(os.environ.get("PORT", "10000")),
        proxy_headers=True,
        forwarded_allow_ips="*",
        server_header=False,
        workers=1,
    )


if __name__ == "__main__":
    main()
