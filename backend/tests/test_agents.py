"""LangGraph workflows (CLAUDE.md §11, §21): only listed tasks run, runs are recorded without
content, deterministic checks happen before any provider call, tracing stays off."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents import supervisor
from app.agents.runs import AgentRun
from app.db.session import new_session
from app.providers.guard import ProviderUsage
from tests.auth_helpers import register_and_verify
from tests.conftest import Outbox
from tests.test_learning import PHOTO, _ready, _req
from tests.test_learning_study import FakeLLM, fake, labels, settings  # noqa: F401  (fixtures)


def test_tracing_is_forced_off() -> None:
    for var in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
        assert os.environ[var] == "false"


def test_only_listed_tasks_can_run() -> None:
    assert set(supervisor.SPECIALISTS) == {"learning.summary", "learning.quiz"}
    with new_session() as db, pytest.raises(ValueError, match="unknown task"):
        supervisor.dispatch(db, "shell.exec", user_id=None, state={})


def test_graphs_have_the_documented_steps() -> None:
    summary = supervisor._compiled("learning.summary").get_graph()
    quiz = supervisor._compiled("learning.quiz").get_graph()
    assert {"prepare", "generate", "ground"} <= set(summary.nodes)
    assert {"prepare", "generate", "validate", "persist"} <= set(quiz.nodes)


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_run_is_recorded_without_content(
    client: TestClient,
    outbox: Outbox,
    fake: FakeLLM,  # noqa: F811
) -> None:
    t = register_and_verify(client, outbox, "ag1@example.com")
    d = _ready(client, t, PHOTO.encode(), "bio.txt")
    fake.reply = lambda system, user: {
        "points": [
            {"text": "Photosynthesis happens in the chloroplast.", "sources": [labels(user)[0]]}
        ]
    }
    assert (
        _req(client, t, "POST", "/learning/summaries", {"document_ids": [d["id"]]}).status_code
        == 200
    )
    with new_session() as db:
        run = db.scalars(select(AgentRun)).one()
        assert run.graph == "learning.summary" and run.status == "ok"
        assert run.nodes == ["prepare", "generate", "ground"]
        assert run.latency_ms >= 0 and run.user_id is not None
        stored = repr({c.name: getattr(run, c.name) for c in AgentRun.__table__.columns}).lower()
        assert "chloroplast" not in stored and "photosynthesis" not in stored


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_checks_fail_before_any_provider_call(
    client: TestClient,
    outbox: Outbox,
    fake: FakeLLM,  # noqa: F811
) -> None:
    t = register_and_verify(client, outbox, "ag2@example.com")
    r = _req(
        client,
        t,
        "POST",
        "/learning/quizzes",
        {"document_ids": ["00000000-0000-0000-0000-000000000000"]},
    )
    assert r.status_code == 404
    assert fake.calls == []
    with new_session() as db:
        run = db.scalars(select(AgentRun)).one()
        assert run.graph == "learning.quiz" and run.status == "refused"
        assert run.error_category == "not_found" and run.nodes == []
        assert db.scalar(select(ProviderUsage.id)) is None
