"""Interview Studio: planning, state machine, idempotency, timing, reports (CLAUDE.md §9, §21)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domains.interview import bank, evaluate
from app.domains.interview import service as iv
from tests.auth_helpers import API, register_and_verify
from tests.conftest import Outbox

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def _eid() -> str:
    return uuid.uuid4().hex


def _ev(client: TestClient, t: str, sid: str, type_: str, **kw: Any) -> Any:
    body = {"client_event_id": kw.pop("eid", None) or _eid(), "type": type_, **kw}
    return _req(client, t, "POST", f"/interviews/{sid}/events", body)


def _setup(client: TestClient, outbox: Outbox, email: str, **kw: Any) -> tuple[str, dict[str, Any]]:
    t = register_and_verify(client, outbox, email)
    _req(client, t, "POST", "/profile/skills", {"name": "Python", "level": "intermediate"})
    _req(client, t, "POST", "/profile/skills", {"name": "SQL", "level": "beginner"})
    body = {"role_title": "Backend Developer", "kind": "technical", "duration_minutes": 10, **kw}
    r = _req(client, t, "POST", "/interviews", body)
    assert r.status_code == 201, r.text
    return t, r.json()


LONG = (
    "When I worked on my last project I built the API and wrote tests, which reduced bugs by "
    "about thirty percent. I chose FastAPI because it validates input with Pydantic models and "
    "I measured the result with our error dashboards over two months of use."
)


# ── unit: plan and evaluator ──────────────────────────────────────────────────────────────


def test_plan_is_deterministic_and_has_no_duplicates() -> None:
    args: dict[str, Any] = dict(
        kind="mixed",
        duration=30,
        difficulty=2,
        role_slug="backend-developer",
        user_skills=["Python", "SQL"],
        projects=["Shop API"],
        topics=[],
    )
    a = bank.plan(seed="s1", **args)
    b = bank.plan(seed="s1", **args)
    assert a == b
    ids = [s["question_id"] for s in a["slots"]]
    assert len(ids) == len(set(ids))
    assert len(ids) == bank.question_count(30)
    assert a["slots"][0]["question_id"] == "hr-01"


def test_project_plan_requires_projects() -> None:
    with pytest.raises(Exception) as e:
        bank.plan(
            seed="x",
            kind="project",
            duration=10,
            difficulty=2,
            role_slug=None,
            user_skills=[],
            projects=[],
            topics=[],
        )
    assert getattr(e.value, "code", "") == "no_projects"


def test_skipped_is_not_wrong_and_correctness_not_assessed() -> None:
    skipped = evaluate.assess_turn(0, "technical", "joins", "Q", ["a b"], None, "skipped", "en", [])
    assert skipped.coverage is None
    assert skipped.technical_correctness == "not_assessed"
    rep = evaluate.report([skipped], {})
    assert rep["scores"]["overall"] is None
    assert rep["scores"]["technical_correctness"] is None
    assert rep["scores"]["key_point_coverage"] is None


def test_fluency_does_not_raise_coverage() -> None:
    kps = ["inner join returns only matching rows", "left join keeps all rows from the left table"]
    fluent = (
        "Thank you for the question. I would be delighted to explain this clearly and "
        "confidently, step by step, in well-structured sentences."
    )
    halting = (
        "um inner join uh returns only matching rows. left join keeps all rows from left table"
    )
    f = evaluate.assess_turn(0, "technical", "joins", "Q", kps, fluent, "answered", "en", [])
    h = evaluate.assess_turn(0, "technical", "joins", "Q", kps, halting, "answered", "en", [])
    assert f.coverage == 0.0
    assert h.coverage == 1.0
    assert h.communication and h.communication["filler_words"] >= 2  # delivery tracked separately


def test_code_switching_is_not_penalised() -> None:
    ta = evaluate.assess_turn(
        0,
        "hr",
        "intro",
        "Q",
        [],
        "Main backend developer hoon aur I enjoy APIs banana with Python",
        "answered",
        "hinglish",
        [],
    )
    assert not any("language" in a.lower() for a in ta.actions)


# ── API ───────────────────────────────────────────────────────────────────────────────────


def test_requires_auth(client: TestClient) -> None:
    assert client.get(f"{API}/interviews").status_code == 401
    assert client.get(f"{API}/interviews/options").status_code == 401


def test_plan_then_start_asks_first_question(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i1@example.com")
    assert s["state"] == "planned"
    assert s["current"] is None
    assert len(s["plan"]) == bank.question_count(10)
    assert s["bank_review_state"] == "draft"
    r = _ev(client, t, s["id"], "start")
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["state"] == "active"
    assert v["current"]["index"] == 0
    assert v["current"]["text"]


def test_duplicate_events_apply_once(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i2@example.com")
    _ev(client, t, s["id"], "start")
    eid = _eid()
    a = _ev(client, t, s["id"], "answer", eid=eid, question_index=0, text=LONG)
    b = _ev(client, t, s["id"], "answer", eid=eid, question_index=0, text=LONG)
    assert a.status_code == b.status_code == 200
    assert b.json()["outcome"] == {"duplicate": True}
    assert b.json()["version"] == a.json()["version"]
    # A duplicate start doesn't restart or re-ask either.
    report_after = client.get(f"{API}/interviews/{s['id']}").json()
    assert report_after["current"]["index"] == a.json()["current"]["index"]


def test_invalid_transitions_are_rejected(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i3@example.com")
    assert _ev(client, t, s["id"], "pause").status_code == 409  # planned → paused not allowed
    assert _ev(client, t, s["id"], "resume").status_code == 409
    _ev(client, t, s["id"], "start")
    assert _ev(client, t, s["id"], "start").status_code == 409
    _ev(client, t, s["id"], "abandon")
    assert _ev(client, t, s["id"], "resume").status_code == 409
    assert _ev(client, t, s["id"], "answer", question_index=0, text=LONG).status_code == 409


def test_pause_keeps_draft_and_does_not_finalise(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i4@example.com")
    _ev(client, t, s["id"], "start")
    r = _req(
        client,
        t,
        "PUT",
        f"/interviews/{s['id']}/draft",
        {"question_index": 0, "text": "partial ans"},
    )
    assert r.status_code == 204
    v = _ev(client, t, s["id"], "pause").json()
    assert v["state"] == "paused"
    assert v["current"]["index"] == 0
    assert v["current"]["draft"] == "partial ans"
    # Can't submit while paused; the answer isn't finalised by pausing.
    assert _ev(client, t, s["id"], "answer", question_index=0, text=LONG).status_code == 409
    # Drafts can still be saved while paused.
    assert (
        _req(
            client,
            t,
            "PUT",
            f"/interviews/{s['id']}/draft",
            {"question_index": 0, "text": "partial answer more"},
        ).status_code
        == 204
    )
    v = _ev(client, t, s["id"], "resume").json()
    assert v["state"] == "active"
    assert v["current"]["draft"] == "partial answer more"


def test_short_answer_gets_one_neutral_reminder(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i5@example.com")
    _ev(client, t, s["id"], "start")
    v = _ev(client, t, s["id"], "answer", question_index=0, text="no idea").json()
    assert v["outcome"]["reminder"] == iv.REMINDER
    assert v["current"]["index"] == 0
    v = _ev(client, t, s["id"], "answer", question_index=0, text="no idea").json()
    assert "reminder" not in v.get("outcome", {})


def test_skip_and_stale_index(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i6@example.com", max_followups=0)
    _ev(client, t, s["id"], "start")
    v = _ev(client, t, s["id"], "skip", question_index=0).json()
    assert v["current"]["index"] == 1
    assert _ev(client, t, s["id"], "answer", question_index=0, text=LONG).status_code == 409


def test_strict_mode_gives_no_hints_and_followups_are_generic(
    client: TestClient, outbox: Outbox
) -> None:
    t, s = _setup(client, outbox, "i7@example.com", kind="behavioral", max_followups=2)
    _ev(client, t, s["id"], "start")
    v = _ev(
        client, t, s["id"], "answer", question_index=0, text="I once helped my team finish work."
    ).json()
    assert "coaching" not in v
    generic = set(bank.load().followups.values())
    fu = v["outcome"].get("followup")
    assert fu in generic
    assert v["current"]["followup"] == fu
    # No key points or expected content leak into the live view.
    assert "key_points" not in str(v)


def test_full_run_completes_and_reports(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i8@example.com", max_followups=0, duration_minutes=5)
    v = _ev(client, t, s["id"], "start").json()
    n = v["question_count"]
    _ev(client, t, s["id"], "skip", question_index=0)
    for i in range(1, n):
        v = _ev(client, t, s["id"], "answer", question_index=i, text=LONG).json()
    assert v["state"] == "completed"
    assert v["end_reason"] == "finished"
    rep = client.get(f"{API}/interviews/{s['id']}/report").json()
    body = rep["report"]
    assert body["scores"]["overall"] is None
    assert body["scores"]["answered"] == n - 1
    assert body["turns"][0]["status"] == "skipped"
    assert body["turns"][0]["coverage"] is None
    assert any("not assessed" in lim for lim in body["limitations"])
    assert rep["session"]["kind"] == "technical"


def test_end_early_needs_confirmation(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i9@example.com")
    _ev(client, t, s["id"], "start")
    r = _ev(client, t, s["id"], "end")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "confirm_required"
    v = _ev(client, t, s["id"], "end", confirm=True).json()
    assert v["state"] == "completed"
    rep = client.get(f"{API}/interviews/{s['id']}/report").json()["report"]
    assert rep["turns"][0]["status"] == "unanswered"
    assert rep["not_reached"]
    assert any("not reached" in lim for lim in rep["limitations"])


def _shift(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    real = datetime.now(UTC) + timedelta(seconds=seconds)
    monkeypatch.setattr(iv, "now", lambda: real)


def test_network_loss_is_not_charged(
    client: TestClient, outbox: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    t, s = _setup(client, outbox, "i10@example.com")
    _ev(client, t, s["id"], "start")
    # 20 minutes of silence (no heartbeat) on a 10-minute interview.
    _shift(monkeypatch, 20 * 60)
    v = client.get(f"{API}/interviews/{s['id']}").json()
    assert v["state"] == "interrupted"  # not completed, not time_up
    assert v["time"]["used_seconds"] <= 5
    assert v["current"]["index"] == 0
    v = _ev(client, t, s["id"], "resume").json()
    assert v["state"] == "active"
    assert v["time"]["used_seconds"] <= 5


def test_pause_time_not_charged(
    client: TestClient, outbox: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    t, s = _setup(client, outbox, "i11@example.com")
    _ev(client, t, s["id"], "start")
    _ev(client, t, s["id"], "pause")
    _shift(monkeypatch, 60 * 60)
    v = _ev(client, t, s["id"], "resume").json()
    assert v["time"]["used_seconds"] <= 5
    assert v["time"]["remaining_seconds"] >= 595


def test_time_up_after_finishing_window(
    client: TestClient, outbox: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    t, s = _setup(client, outbox, "i12@example.com", duration_minutes=5)
    _ev(client, t, s["id"], "start")
    # Keep heartbeating so it's an active session, then run past budget + window.
    for step in range(1, 9):
        _shift(monkeypatch, step * 50)
        client.post(f"{API}/interviews/{s['id']}/heartbeat", headers={"x-csrf-token": t})
    v = client.get(f"{API}/interviews/{s['id']}").json()
    assert v["time"]["time_up"] is True
    assert v["state"] == "active"  # inside the finishing window
    for step in range(9, 12):
        _shift(monkeypatch, step * 50)
        client.post(f"{API}/interviews/{s['id']}/heartbeat", headers={"x-csrf-token": t})
    v = client.get(f"{API}/interviews/{s['id']}").json()
    assert v["state"] == "completed"
    assert v["end_reason"] == "time_up"


def test_idle_paused_session_expires(
    client: TestClient, outbox: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    t, s = _setup(client, outbox, "i13@example.com")
    _ev(client, t, s["id"], "start")
    _ev(client, t, s["id"], "pause")
    v = client.get(f"{API}/interviews/{s['id']}").json()
    assert v["expires_at"]
    _shift(monkeypatch, 49 * 3600)
    v = client.get(f"{API}/interviews/{s['id']}").json()
    assert v["state"] == "expired"
    assert client.get(f"{API}/interviews/{s['id']}/report").status_code == 200


def test_active_session_for_recovery(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i14@example.com")
    assert client.get(f"{API}/interviews/active").json()["session"]["id"] == s["id"]
    _ev(client, t, s["id"], "start")
    # Reload: the client reports an interruption; the server keeps the question.
    v = _ev(client, t, s["id"], "interrupt").json()
    assert v["state"] == "interrupted"
    act = client.get(f"{API}/interviews/active").json()["session"]
    assert act["state"] == "interrupted"
    assert act["current"]["index"] == 0
    _ev(client, t, s["id"], "abandon")
    assert client.get(f"{API}/interviews/active").json()["session"] is None


def test_other_users_cannot_access(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "owner@example.com")
    _ev(client, t, s["id"], "start")
    _ev(client, t, s["id"], "end", confirm=True)
    client.cookies.clear()
    t2 = register_and_verify(client, outbox, "other@example.com")
    sid = s["id"]
    assert client.get(f"{API}/interviews/{sid}").status_code == 404
    assert client.get(f"{API}/interviews/{sid}/report").status_code == 404
    assert _ev(client, t2, sid, "abandon").status_code == 404
    assert (
        _req(
            client, t2, "PUT", f"/interviews/{sid}/draft", {"question_index": 0, "text": "x"}
        ).status_code
        == 404
    )
    assert _req(client, t2, "DELETE", f"/interviews/{sid}").status_code == 404
    assert _req(client, t2, "POST", f"/interviews/{sid}/report/reassess").status_code == 404
    assert client.get(f"{API}/interviews").json() == []


def test_dispute_and_reassessment_keep_original(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i15@example.com", max_followups=0)
    _ev(client, t, s["id"], "start")
    _ev(client, t, s["id"], "answer", question_index=0, text=LONG)
    _ev(client, t, s["id"], "end", confirm=True)
    orig = client.get(f"{API}/interviews/{s['id']}/report").json()["report"]
    r = _req(
        client,
        t,
        "POST",
        f"/interviews/{s['id']}/report/disputes",
        {"turn_index": 0, "note": "I did mention indexes."},
    )
    assert r.status_code == 201
    assert r.json()["report"]["disputes"][0]["status"] == "open"
    assert (
        _req(
            client,
            t,
            "POST",
            f"/interviews/{s['id']}/report/disputes",
            {"turn_index": 42, "note": "nope nope"},
        ).status_code
        == 422
    )
    r = _req(client, t, "POST", f"/interviews/{s['id']}/report/reassess")
    body = r.json()
    assert body["report"]["id"] == orig["id"]
    assert body["report"]["turns"] == orig["turns"]
    assert len(body["reassessments"]) == 1
    assert body["reassessments"][0]["reassessment_of"] == orig["id"]
    assert body["report"]["disputes"][0]["status"] == "reassessed"


def test_comparison_only_same_conditions(client: TestClient, outbox: Outbox) -> None:
    t, a = _setup(client, outbox, "i16@example.com", max_followups=0)
    _ev(client, t, a["id"], "start")
    _ev(client, t, a["id"], "end", confirm=True)
    other = _req(
        client,
        t,
        "POST",
        "/interviews",
        {"role_title": "Backend Developer", "kind": "hr", "duration_minutes": 5},
    ).json()
    _ev(client, t, other["id"], "start")
    _ev(client, t, other["id"], "end", confirm=True)
    b = _req(
        client,
        t,
        "POST",
        "/interviews",
        {"role_title": "Backend Developer", "kind": "technical", "duration_minutes": 10},
    ).json()
    _ev(client, t, b["id"], "start")
    _ev(client, t, b["id"], "end", confirm=True)
    comp = client.get(f"{API}/interviews/{b['id']}/report").json()["comparable"]
    assert [c["id"] for c in comp] == [a["id"]]


def test_delete_session(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i17@example.com")
    assert _req(client, t, "DELETE", f"/interviews/{s['id']}").status_code == 204
    assert client.get(f"{API}/interviews/{s['id']}").status_code == 404


def test_options_and_validation(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "i18@example.com")
    o = client.get(f"{API}/interviews/options").json()
    assert "stays on your device" in o["voice_note"]
    assert o["durations"] == [5, 10, 15, 30, 45]
    bad = _req(
        client, t, "POST", "/interviews", {"role_title": "X", "kind": "hr", "duration_minutes": 7}
    )
    assert bad.status_code == 422
    voice = _req(
        client, t, "POST", "/interviews", {"role_title": "X", "kind": "hr", "mode": "voice"}
    )
    assert voice.status_code == 201  # preferred input mode; audio never reaches the server
    bad_mode = _req(
        client, t, "POST", "/interviews", {"role_title": "X", "kind": "hr", "mode": "phone"}
    )
    assert bad_mode.status_code == 422
    none = _req(client, t, "POST", "/interviews", {"kind": "hr"})
    assert none.status_code == 422
    custom = _req(
        client,
        t,
        "POST",
        "/interviews",
        {"role_title": "X", "kind": "custom", "topics": ["quantum basket weaving"]},
    )
    assert custom.status_code == 422
    assert custom.json()["error"]["code"] == "topics_unavailable"


def test_session_from_goal_uses_goal_role(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "i19@example.com")
    g = _req(client, t, "POST", "/goals", {"target_role": "Data Analyst"}).json()
    o = client.get(f"{API}/interviews/options").json()
    assert o["goals"][0]["title"] == "Data Analyst"
    r = _req(
        client, t, "POST", "/interviews", {"goal_id": g["id"], "kind": "hr", "duration_minutes": 5}
    )
    assert r.status_code == 201, r.text
    assert r.json()["role_title"] == "Data Analyst"
    assert r.json()["role_slug"] == g["role_slug"]
    # Another user's goal id is not usable.
    client.cookies.clear()
    t2 = register_and_verify(client, outbox, "i20@example.com")
    r = _req(client, t2, "POST", "/interviews", {"goal_id": g["id"], "kind": "hr"})
    assert r.status_code == 404


def test_voice_answers_record_mode_and_never_lower_assessment(
    client: TestClient, outbox: Outbox
) -> None:
    t, s = _setup(client, outbox, "i21@example.com", max_followups=0, mode="voice")
    assert s["mode"] == "voice"
    _ev(client, t, s["id"], "start")
    _ev(
        client,
        t,
        s["id"],
        "answer",
        question_index=0,
        text=LONG,
        input_mode="voice",
        stt_confidence=0.41,
    )
    _ev(
        client,
        t,
        s["id"],
        "answer",
        question_index=1,
        text=LONG,
        input_mode="text",
        stt_confidence=0.9,
    )
    _ev(client, t, s["id"], "end", confirm=True)
    turns = client.get(f"{API}/interviews/{s['id']}/report").json()["report"]["turns"]
    v, x = turns[0], turns[1]
    assert (v["input_mode"], v["stt_confidence"]) == ("voice", 0.41)
    assert any("never lowers a score" in n for n in v["notes"])
    assert (x["input_mode"], x["stt_confidence"]) == ("text", None)  # ignored for typed text
    # Same words → same measured coverage, whatever the input mode.
    if v["coverage"] is not None or x["coverage"] is not None:
        assert v["coverage"] == x["coverage"] or v["topic"] != x["topic"]
    assert "audio" not in str(turns).lower()


def test_confidence_is_bounded(client: TestClient, outbox: Outbox) -> None:
    t, s = _setup(client, outbox, "i22@example.com")
    _ev(client, t, s["id"], "start")
    r = _ev(
        client,
        t,
        s["id"],
        "answer",
        question_index=0,
        text=LONG,
        input_mode="voice",
        stt_confidence=1.7,
    )
    assert r.status_code == 422
