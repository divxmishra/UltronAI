"""Background worker: ``python -m app.worker`` (run from ./backend).

One process, one job at a time (bounded concurrency for an 8 GB laptop / small VM).
Polls with backoff while idle; stops cleanly on Ctrl+C / SIGTERM.
"""

from __future__ import annotations

import signal
import socket
import threading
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
# Embedded mode (decision 0020): when idle, wait up to this long between polls. The API wakes
# the worker as soon as it queues a job, so long idle waits let a scale-to-zero database
# (Neon free) suspend instead of being kept awake by polling.
EMBEDDED_IDLE_MAX = 600.0

_stop = threading.Event()


def _handle(signum: int, frame: FrameType | None) -> None:
    _stop.set()


def run(stop: threading.Event, *, idle_max: float = IDLE_MAX, name: str | None = None) -> None:
    """Claim and run jobs until ``stop`` is set. Waits on ``jobs.wakeup`` while idle."""
    name = name or f"{socket.gethostname()}:{uuid.uuid4().hex[:6]}"
    log.info("worker started", extra={"fields": {"worker": name}})
    idle = IDLE_MIN
    last_recovery = float("-inf")
    while not stop.is_set():
        try:
            with new_session() as db:
                if time.monotonic() - last_recovery > 60:
                    jobs.recover_stale(db)
                    # Daily retention and housekeeping; idempotent per UTC day.
                    privacy.schedule_daily(db)
                    last_recovery = time.monotonic()
                job = jobs.run_one(db, name)
        except Exception:  # keep the loop alive (e.g. the database is briefly unreachable)
            log.exception("worker loop error", extra={"fields": {"worker": name}})
            job = None
            idle = max(idle, 5.0)
        if stop.is_set():
            break
        if job is None:
            # A queued job sets the wakeup; retry a few times quickly in case its
            # transaction had not committed yet when we looked.
            if jobs.wakeup.wait(idle):
                jobs.wakeup.clear()
                idle = IDLE_MIN
            else:
                idle = min(idle_max, idle * 2)
        else:
            idle = IDLE_MIN
    log.info("worker stopped", extra={"fields": {"worker": name}})


class EmbeddedWorker:
    """The worker loop on a daemon thread inside the API process."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=run,
            args=(self._stop,),
            kwargs={"idle_max": EMBEDDED_IDLE_MAX},
            name="ultron-embedded-worker",
            daemon=True,
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 20.0) -> None:
        self._stop.set()
        jobs.wakeup.set()
        self._thread.join(timeout)


def main() -> None:
    from app.core.config import get_settings

    configure_logging(get_settings().log_level)
    signal.signal(signal.SIGINT, _handle)
    signal.signal(signal.SIGTERM, _handle)
    run(_stop)


if __name__ == "__main__":
    main()
