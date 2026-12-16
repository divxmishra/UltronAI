"""Roadmaps (CLAUDE.md §8, §21): deterministic generation, proposals need approval, profile
changes create a diff instead of editing the accepted roadmap, progress is learning only,
shared foundations, scheduling, isolation."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domains.career.engine import MatchResult, SkillMatch
from app.domains.roadmap import generator
from tests.auth_helpers import API, register_and_verify
from tests.conftest import Outbox


def _result(required: list[SkillMatch], preferred: list[SkillMatch]) -> MatchResult:
    return MatchResult(
        score=0,
        formula_version="match-v1",
        catalogue_version="roles-v1",
        weights={},
        components=[],
        required=required,
        preferred=preferred,
        eligibility=None,
        inputs_hash="x",
    )


# ── unit ──────────────────────────────────────────────────────────────────────────────────


def test_generation_is_deterministic_and_ordered() -> None:
    res = _result(
        [
            SkillMatch(["sql"], "matched", "skill: SQL"),
            SkillMatch(["statistics"], "missing", None),
            SkillMatch(["mysql"], "transferable", "skill: PostgreSQL (related)"),
        ],
        [SkillMatch(["pandas"], "missing", None)],
    )
    a, b = generator.generate(res), generator.generate(res)
    assert a == b
    keys = [t["key"] for t in a]
    assert keys == [
        "statistics:basics",
        "statistics:practice",
        "statistics:project",
        "mysql:bridge",
        "mysql:project",
        "pandas:basics",
        "pandas:practice",
    ]
    assert not any(t["skill"] == "sql" for t in a)  # matched skills get no tasks
    assert a[1]["prerequisites"] == ["statistics:basics"]
    assert "skill: PostgreSQL" in a[3]["objective"]
    for t in a:  # every task has the §8 structure; no external links are invented
        for k in ("objective", "instructions", "deliverable", "difficulty", "assessment", "hours"):
            assert t[k]
        assert all(not r.startswith("http") for r in t["resources"])


def test_diff_and_schedule() -> None:
    old = [
        {"key": "a:basics", "title": "A", "hours": 7},
        {"key": "b:basics", "title": "B", "hours": 7},
    ]
    new = [
        {"key": "b:basics", "title": "B", "hours": 7},
        {"key": "c:basics", "title": "C", "hours": 7},
    ]
    d = generator.diff(old, new)
    assert d == {
        "added": [{"key": "c:basics", "title": "C"}],
        "removed": [{"key": "a:basics", "title": "A"}],
        "unchanged": 1,
    }
    start = date(2026, 1, 1)
    s = generator.schedule(new, {}, start=start, hours_per_week=7, today=date(2026, 1, 20))
    assert s["b:basics"] == {"due": "2026-01-08", "overdue": True}
    assert s["c:basics"]["due"] == "2026-01-15"
    # Finished work takes no time; later tasks move up.
    s2 = generator.schedule(new, {"b:basics": "done"}, start=start, hours_per_week=7, today=start)
    assert s2["b:basics"]["due"] is None
    assert s2["c:basics"] == {"due": "2026-01-08", "overdue": False}


# ── API ───────────────────────────────────────────────────────────────────────────────────


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


@pytest.mark.usefixtures("clean_db")
def test_roadmap_requires_approval_and_profile_changes_become_proposals(
    client: TestClient, outbox: Outbox
) -> None:
    t = register_and_verify(client, outbox, "rm1@example.com")
    g = _req(client, t, "POST", "/goals", {"target_role": "Data Analyst"}).json()
    r = _req(client, t, "POST", "/roadmaps", {"goal_id": g["id"], "hours_per_week": 7})
    assert r.status_code == 201, r.text
    rm = r.json()
    # Nothing is active until the user accepts the proposal.
    assert rm["accepted_version"] is None and rm["tasks"] == []
    prop = rm["pending_proposal"]
    assert prop["number"] == 1 and prop["status"] == "proposed"
    assert prop["basis"]["catalogue_review_state"] == "draft"
    assert any(x["key"] == "sql:basics" for x in prop["tasks"])
    assert _req(client, t, "POST", "/roadmaps", {"goal_id": g["id"]}).status_code == 409

    rm = _req(
        client, t, "POST", f"/roadmaps/{rm['id']}/versions/1/decision", {"decision": "accept"}
    ).json()
    assert rm["accepted_version"]["number"] == 1
    assert rm["tasks"][0]["due"] is not None
    assert rm["update_available"] is False
    again = _req(
        client, t, "POST", f"/roadmaps/{rm['id']}/versions/1/decision", {"decision": "reject"}
    )
    assert again.status_code == 409

    # A confirmed profile change does not edit the accepted roadmap...
    _req(client, t, "POST", "/profile/skills", {"name": "SQL"})
    rm2 = _req(client, t, "GET", f"/roadmaps/{rm['id']}").json()
    assert [x["key"] for x in rm2["tasks"]] == [x["key"] for x in rm["tasks"]]
    assert rm2["update_available"] is True
    # ...it becomes a proposal with a diff the user decides on.
    rm3 = _req(client, t, "POST", f"/roadmaps/{rm['id']}/proposals").json()
    removed = {x["key"] for x in rm3["pending_proposal"]["diff"]["removed"]}
    assert {"sql:basics", "sql:practice", "sql:project"} <= removed
    rm4 = _req(
        client, t, "POST", f"/roadmaps/{rm['id']}/versions/2/decision", {"decision": "reject"}
    ).json()
    assert rm4["accepted_version"]["number"] == 1  # rejecting keeps the old roadmap
    assert [h["status"] for h in rm4["history"]] == ["accepted", "rejected"]


@pytest.mark.usefixtures("clean_db")
def test_progress_is_learning_only_and_shared(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "rm2@example.com")
    g1 = _req(client, t, "POST", "/goals", {"target_role": "Data Analyst"}).json()
    g2 = _req(client, t, "POST", "/goals", {"target_role": "Data Scientist"}).json()
    ids = []
    for g in (g1, g2):
        rm = _req(client, t, "POST", "/roadmaps", {"goal_id": g["id"]}).json()
        _req(client, t, "POST", f"/roadmaps/{rm['id']}/versions/1/decision", {"decision": "accept"})
        ids.append(rm["id"])
    a = _req(client, t, "GET", f"/roadmaps/{ids[0]}").json()
    b = _req(client, t, "GET", f"/roadmaps/{ids[1]}").json()
    shared = {x["key"] for x in a["tasks"]} & {x["key"] for x in b["tasks"]}
    assert shared, "Data Analyst and Data Scientist share foundations"
    key = sorted(shared)[0]
    r = _req(
        client,
        t,
        "PUT",
        f"/roadmaps/tasks/{key}/progress",
        {"status": "done", "evidence_note": "notes.md"},
    )
    assert r.status_code == 200
    for rid in ids:  # progress shows in both roadmaps
        d = _req(client, t, "GET", f"/roadmaps/{rid}").json()
        assert next(x for x in d["tasks"] if x["key"] == key)["status"] == "done"
        assert d["progress"]["done"] == 1
        # finishing tasks never adds the skill to the confirmed profile
        skill = next(x for x in d["tasks"] if x["key"] == key)["skill"]
        assert next(s for s in d["skills"] if s["skill"] == skill)["in_confirmed_profile"] is False
    assert client.get(f"{API}/profile/skills").json() == []
    assert (
        _req(
            client, t, "PUT", "/roadmaps/tasks/made-up:basics/progress", {"status": "done"}
        ).status_code
        == 404
    )

    # Reschedule and hours
    d = _req(
        client,
        t,
        "PATCH",
        f"/roadmaps/{ids[0]}",
        {"hours_per_week": 20, "reschedule_from_today": True},
    ).json()
    assert d["hours_per_week"] == 20
    ov = _req(client, t, "GET", "/roadmaps").json()
    assert len(ov) == 2 and all(x["roadmap"]["accepted"] for x in ov)


@pytest.mark.usefixtures("clean_db")
def test_roadmap_isolation_and_unknown_role(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "rm3@example.com")
    g = _req(client, t, "POST", "/goals", {"target_role": "Data Analyst"}).json()
    rm = _req(client, t, "POST", "/roadmaps", {"goal_id": g["id"]}).json()
    odd = _req(client, t, "POST", "/goals", {"target_role": "Professional Kite Tester"}).json()
    r = _req(client, t, "POST", "/roadmaps", {"goal_id": odd["id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_catalogue_role"

    client.cookies.clear()
    t2 = register_and_verify(client, outbox, "rm4@example.com")
    assert _req(client, t2, "GET", f"/roadmaps/{rm['id']}").status_code == 404
    assert _req(client, t2, "POST", "/roadmaps", {"goal_id": g["id"]}).status_code == 404
    assert (
        _req(
            client, t2, "POST", f"/roadmaps/{rm['id']}/versions/1/decision", {"decision": "accept"}
        ).status_code
        == 404
    )
    assert _req(client, t2, "DELETE", f"/roadmaps/{rm['id']}").status_code == 404
    assert (
        _req(
            client, t2, "PUT", "/roadmaps/tasks/sql:basics/progress", {"status": "done"}
        ).status_code
        == 404
    )
    assert _req(client, t2, "GET", "/roadmaps").json() == []
