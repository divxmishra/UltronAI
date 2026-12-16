"""Background worker: ``python -m app.worker`` (run from ./backend).

One process, one job at a time (bounded concurrency for an 8 GB laptop / small VM).
Polls with backoff while idle; stops cleanly on Ctrl+C / SIGTERM.
"""

from __future__ import annotations

import signal
import socket
import time
import uuid
from types import FrameType

from app.core import jobs
from app.core.logging import configure_logging, get_logger

# Every ORM model must be registered (foreign keys resolve across domains), then the
# modules that register job handlers.
from app.db import models as _models  # noqa: F401
from app.db.session import new_session
from app.domains.learning import service as _learning_tasks  # noqa: F401
from app.domains.privacy import service as privacy
from app.domains.resume import tasks as _resume_tasks  # noqa: F401

log = get_logger(__name__)
IDLE_MIN, IDLE_MAX = 1.0, 10.0

_stop = False


def _handle(signum: int, frame: FrameType | None) -> None:
    global _stop
    _stop = True


def main() -> None:
    from app.core.config import get_settings

    configure_logging(get_settings().log_level)
    signal.signal(signal.SIGINT, _handle)
    signal.signal(signal.SIGTERM, _handle)
    name = f"{socket.gethostname()}:{uuid.uuid4().hex[:6]}"
    log.info("worker started", extra={"fields": {"worker": name}})
    idle = IDLE_MIN
    last_recovery = 0.0
    while not _stop:
        with new_session() as db:
            if time.monotonic() - last_recovery > 60:
                jobs.recover_stale(db)
                # Daily retention and housekeeping; idempotent per UTC day.
                privacy.schedule_daily(db)
                last_recovery = time.monotonic()
            job = jobs.run_one(db, name)
        if job is None:
            time.sleep(idle)
            idle = min(IDLE_MAX, idle * 2)
        else:
            idle = IDLE_MIN
    log.info("worker stopped", extra={"fields": {"worker": name}})


if __name__ == "__main__":
    main()
