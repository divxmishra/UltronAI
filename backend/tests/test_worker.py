"""The worker runs in its own process: its imports alone must register every model."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_worker_process_resolves_all_foreign_keys() -> None:
    code = (
        "import app.worker\n"
        "from app.db.base import Base\n"
        "cols = [fk.column for t in Base.metadata.tables.values() for fk in t.foreign_keys]\n"
        "assert 'resume.extract' in app.worker.jobs._HANDLERS\n"
        "print(len(cols))\n"
    )
    r = subprocess.run(  # noqa: S603 — fixed interpreter and code
        [sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, timeout=60
    )
    assert r.returncode == 0, r.stderr[-2000:]
    assert int(r.stdout.strip()) > 10
