"""Communication practice (CLAUDE.md §9 coaching, §21): deterministic metrics, no accent or
personality inference, voice confidence never counts against the user, per-user isolation."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domains.coaching import metrics, service
from tests.auth_helpers import API, register_and_verify
from tests.conftest import Outbox

# ── unit ──────────────────────────────────────────────────────────────────────────────────


def test_read_aloud_match_is_word_level_and_ordered() -> None:
    passage = "Keep each sentence short and pause between ideas."
    perfect = metrics.read_aloud_match(passage, "keep each sentence short and pause between ideas")
    assert perfect == {"match_percent": 100, "missed_words": []}
    partial = metrics.read_aloud_match(passage, "keep each sentence and pause")
    assert partial["match_percent"] < 100
    assert "short" in partial["missed_words"]


def test_read_aloud_handles_devanagari() -> None:
    passage = "छोटे वाक्य बोलिए और थोड़ा रुकिए।"
    assert metrics.read_aloud_match(passage, "छोटे वाक्य बोलिए और थोड़ा रुकिए")["match_percent"] == 100


def test_pace_needs_enough_voice_time() -> None:
    assert metrics.pace(50, None)["band"] == "not_measured"
    assert metrics.pace(50, 3)["band"] == "not_measured"
    assert metrics.pace(140, 60) == {"wpm": 140, "band": "steady"}
    assert metrics.pace(250, 60)["band"] == "fast"


def test_same_input_same_metrics() -> None:
    cfg, prompt = service._prompt("structured", "st-en-1")
    text = "When our demo moved up a week, I split the work and we finished, which reduced risk."
    a = metrics.assess(
        "structured", prompt, text, input_mode="text", duration_seconds=None, mode_cfg=cfg
    )
    b = metrics.assess(
        "structured", prompt, text, input_mode="text", duration_seconds=None, mode_cfg=cfg
    )
    assert a == b
    assert a["version"] == "comm-v1"
    assert a["checks"]["structure"] == {"situation": True, "action": True, "result": True}


def test_code_switching_is_not_penalised() -> None:
    cfg, prompt = service._prompt("spontaneous", "sp-hi-1")
    hinglish = "Mera favourite subject maths hai kyunki problems solve karna mujhe accha lagta hai."
    m = metrics.assess(
        "spontaneous", prompt, hinglish, input_mode="text", duration_seconds=None, mode_cfg=cfg
    )
    flat = str(m).lower()
    for banned in ("accent", "personality", "confidence_score", "code_switch", "language_mix"):
        assert banned not in flat
    assert m["not_assessed"] == ["grammar", "vocabulary", "relevance"]


def test_text_answers_never_get_pace() -> None:
    cfg, prompt = service._prompt("concise", "co-en-1")
    m = metrics.assess(
        "concise", prompt, "word " * 30, input_mode="text", duration_seconds=30, mode_cfg=cfg
    )
    assert m["pace"]["band"] == "not_measured"


# ── API ───────────────────────────────────────────────────────────────────────────────────


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


@pytest.mark.usefixtures("clean_db")
def test_practice_flow_and_isolation(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "c1@example.com")
    modes = _req(client, t, "GET", "/coaching/modes").json()
    ids = [m["id"] for m in modes["modes"]]
    assert ids == [
        "read_aloud",
        "concise",
        "structured",
        "spontaneous",
        "summarize",
        "project",
        "hr",
        "technical",
    ]
    assert modes["status"] == "draft"
    # key points used for checking are not sent to the client up front
    assert all("key_points" not in p for m in modes["modes"] for p in m["prompts"])

    r = _req(
        client,
        t,
        "POST",
        "/coaching/attempts",
        {
            "mode": "summarize",
            "prompt_id": "su-en-1",
            "text": "Customers left at payment because of a duplicate address form and a slow page "
            "load; after fixes, orders increased.",
            "input_mode": "voice",
            "stt_confidence": 0.4,
            "duration_seconds": 12,
        },
    )
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["metrics"]["pace"]["wpm"] is not None
    assert all(k["mentioned"] for k in a["metrics"]["checks"]["key_points"])
    assert a["metrics"]["checks"]["length_percent_of_original"] < 40
    assert "never counts against you" in a["metrics"]["notes"][0]

    # Text input drops voice-only fields.
    r = _req(
        client,
        t,
        "POST",
        "/coaching/attempts",
        {
            "mode": "hr",
            "prompt_id": "hr-en-1",
            "text": "Leading a small team.",
            "stt_confidence": 0.9,
        },
    )
    assert r.status_code == 201
    assert r.json()["stt_confidence"] is None

    assert len(_req(client, t, "GET", "/coaching/attempts").json()) == 2
    assert len(_req(client, t, "GET", "/coaching/attempts?mode=hr").json()) == 1

    # Another user can't see or delete it.
    client.cookies.clear()
    t2 = register_and_verify(client, outbox, "c2@example.com")
    assert _req(client, t2, "GET", "/coaching/attempts").json() == []
    assert _req(client, t2, "DELETE", f"/coaching/attempts/{a['id']}").status_code == 404


@pytest.mark.usefixtures("clean_db")
def test_validation_and_delete(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "c3@example.com")
    bad = [
        {"mode": "karaoke", "prompt_id": "x", "text": "hi"},
        {"mode": "hr", "prompt_id": "st-en-1", "text": "hi"},  # prompt from another mode
        {"mode": "hr", "prompt_id": "hr-en-1", "text": "   "},
        {"mode": "hr", "prompt_id": "hr-en-1", "text": "hi", "stt_confidence": 2},
        {"mode": "hr", "prompt_id": "hr-en-1", "text": "hi", "duration_seconds": 5000},
        {"mode": "hr", "prompt_id": "hr-en-1", "text": "hi", "audio": "AAAA"},  # never accepted
    ]
    for body in bad:
        assert _req(client, t, "POST", "/coaching/attempts", body).status_code == 422, body
    a = _req(
        client,
        t,
        "POST",
        "/coaching/attempts",
        {"mode": "hr", "prompt_id": "hr-en-1", "text": "Fine."},
    ).json()
    assert _req(client, t, "DELETE", f"/coaching/attempts/{a['id']}").status_code == 204
    assert _req(client, t, "GET", "/coaching/attempts").json() == []
    # CSRF required for writes.
    r = client.post(
        f"{API}/coaching/attempts", json={"mode": "hr", "prompt_id": "hr-en-1", "text": "x"}
    )
    assert r.status_code == 403
