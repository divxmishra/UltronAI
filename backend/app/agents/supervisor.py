"""Supervisor: routes a task to its specialist graph (CLAUDE.md §11).

Only tasks listed in ``SPECIALISTS`` can run; there is no free-form agent action. The
specialists that have no AI step yet (profile, career, interview planning/runtime/evaluation,
coaching, progress) are deterministic services called directly by their routers; they join
this table when they gain an approved AI step.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from functools import cache
from typing import Any

from sqlalchemy.orm import Session

from app.agents import learning
from app.agents.runtime import run_graph

# task → (responsibility, graph builder)
SPECIALISTS: dict[str, tuple[str, Callable[[], Any]]] = {
    "learning.summary": ("Learning/RAG", learning.build_summary_graph),
    "learning.quiz": ("Learning/RAG", learning.build_quiz_graph),
}


@cache
def _compiled(task: str) -> Any:
    return SPECIALISTS[task][1]()


def dispatch(
    db: Session,
    task: str,
    *,
    user_id: uuid.UUID | None,
    state: dict[str, Any],
    **deps: Any,
) -> dict[str, Any]:
    if task not in SPECIALISTS:
        raise ValueError(f"unknown task {task!r}")
    final = run_graph(
        db, _compiled(task), name=task, user_id=user_id, state=state, deps={"db": db, **deps}
    )
    return dict(final["result"])
