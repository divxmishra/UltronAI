"""Run a compiled graph with bounded steps and a redacted run record."""

from __future__ import annotations

import time
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.agents.runs import AgentRun
from app.core.errors import AppError
from app.core.logging import get_logger

log = get_logger(__name__)

# Every graph here is a short, acyclic pipeline; this stops a mistake from looping.
RECURSION_LIMIT = 12


def run_graph(
    db: Session,
    graph: Any,
    *,
    name: str,
    user_id: uuid.UUID | None,
    state: dict[str, Any],
    deps: dict[str, Any],
) -> dict[str, Any]:
    """Invoke ``graph`` and return its final state.

    ``deps`` (database session, registry, transports) travel in the run config, not in the
    state, so they are never serialised. Errors are re-raised unchanged after recording.
    """
    run_id = uuid.uuid4()
    started = time.monotonic()
    final: dict[str, Any] = dict(state)
    nodes: list[str] = []
    status, category = "ok", None
    try:
        for update in graph.stream(
            state,
            config={"configurable": deps, "recursion_limit": RECURSION_LIMIT, "run_id": run_id},
            stream_mode="updates",
        ):
            for node, values in update.items():
                nodes.append(node)
                if values:
                    final.update(values)
        return final
    except AppError as exc:
        status = "refused" if exc.status_code < 500 else "error"
        category = exc.code[:48]
        raise
    except Exception as exc:
        status, category = "error", type(exc).__name__[:48]
        raise
    finally:
        latency = (time.monotonic() - started) * 1000
        try:
            db.add(
                AgentRun(
                    id=run_id,
                    graph=name,
                    user_id=user_id,
                    status=status,
                    error_category=category,
                    nodes=nodes,
                    latency_ms=latency,
                )
            )
            db.commit()
        except Exception:  # recording must never hide the real outcome
            db.rollback()
            log.warning("agent_run_not_recorded", extra={"fields": {"graph": name}})
        log.info(
            "agent_run",
            extra={
                "fields": {
                    "graph": name,
                    "run_id": str(run_id),
                    "status": status,
                    "error_category": category,
                    "nodes": len(nodes),
                    "latency_ms": round(latency),
                }
            },
        )
