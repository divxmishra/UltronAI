"""Progress overview (CLAUDE.md §8, §21): only real records, learning kept apart from profile
skills, per-user isolation."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.auth_helpers import API, register_and_verify
from tests.conftest import Outbox

pytestmark = pytest.mark.usefixtures("clean_db")


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def test_empty_progress_is_honest(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "p0@example.com")
    p = _req(client, t, "GET", "/progress").json()
    assert p["roadmaps"] == [] and p["interviews"] == [] and p["practice"] == []
    assert p["learning"] == {"documents_ready": 0, "searches_last_30_days": 0}


def test_progress_reflects_own_activity_only(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "p1@example.com")
    g = _req(client, t, "POST", "/goals", {"target_role": "Data Analyst"}).json()
    rm = _req(client, t, "POST", "/roadmaps", {"goal_id": g["id"]}).json()
    _req(client, t, "POST", f"/roadmaps/{rm['id']}/versions/1/decision", {"decision": "accept"})
    _req(client, t, "PUT", "/roadmaps/tasks/sql:basics/progress", {"status": "done"})
    for text in ("Um I basically like data.", "I like data because it answers questions."):
        _req(
            client,
            t,
            "POST",
            "/coaching/attempts",
            {"mode": "hr", "prompt_id": "hr-en-1", "text": text},
        )
    p = _req(client, t, "GET", "/progress").json()
    r = p["roadmaps"][0]
    assert r["goal"]["target_role"] == "Data Analyst"
    assert r["roadmap"]["progress"]["done"] == 1
    hr = p["practice"][0]
    assert hr["mode"] == "hr" and hr["attempts"] == 2
    assert hr["first"]["filler_rate_per_100"] > hr["latest"]["filler_rate_per_100"] == 0

    client.cookies.clear()
    t2 = register_and_verify(client, outbox, "p2@example.com")
    p2 = _req(client, t2, "GET", "/progress").json()
    assert p2["roadmaps"] == [] and p2["practice"] == []
