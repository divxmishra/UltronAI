"""Profile, provenance, proposals and goals (CLAUDE.md §6, §8 and §21 regression list)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.auth_helpers import API, register_and_verify
from tests.conftest import Outbox

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def _user(client: TestClient, outbox: Outbox, email: str) -> str:
    return register_and_verify(client, outbox, email)


def _user_id(client: TestClient) -> Any:
    import uuid

    return uuid.UUID(client.get(f"{API}/account/me").json()["id"])


def test_profile_requires_auth(client: TestClient) -> None:
    assert client.get(f"{API}/profile").status_code == 401
    assert client.get(f"{API}/profile/skills").status_code == 401
    assert client.get(f"{API}/goals").status_code == 401
    assert client.get(f"{API}/career/overview").status_code == 401


def test_new_profile_is_empty_and_reports_missing(client: TestClient, outbox: Outbox) -> None:
    _user(client, outbox, "p1@example.com")
    body = client.get(f"{API}/profile").json()
    assert body["counts"] == {
        "education": 0,
        "skills": 0,
        "experience": 0,
        "projects": 0,
        "certifications": 0,
        "goals": 0,
    }
    assert set(body["missing"]) == {"education", "skills", "goals", "preferences"}
    assert body["confirmed_at"] is None


def test_manual_facts_are_declared_and_confirmed(client: TestClient, outbox: Outbox) -> None:
    t = _user(client, outbox, "p2@example.com")
    r = _req(client, t, "POST", "/profile/skills", {"name": "  Python ", "level": "advanced"})
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["name"] == "Python"
    assert s["level"] == "advanced"  # user-declared level is the user's to make
    assert (s["evidence_level"], s["source_kind"], s["review_state"]) == (
        "declared",
        "manual",
        "confirmed",
    )
    dup = _req(client, t, "POST", "/profile/skills", {"name": "python"})
    assert dup.status_code == 409
    r = _req(
        client,
        t,
        "POST",
        "/profile/education",
        {
            "qualification": "B.Tech",
            "level": "undergraduate",
            "status": "pursuing",
            "grading_system": "cgpa_10",
            "score": "8.4",
            "expected_completion": "2027-06",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["score"] == "8.4"  # original grading preserved, never converted
    assert r.json()["grading_system"] == "cgpa_10"


def test_validation_errors_are_field_level(client: TestClient, outbox: Outbox) -> None:
    t = _user(client, outbox, "p3@example.com")
    r = _req(
        client,
        t,
        "POST",
        "/profile/experience",
        {"kind": "employment", "title": "Dev", "start_month": "2025-05", "end_month": "2024-01"},
    )
    assert r.status_code == 422
    r = _req(
        client,
        t,
        "POST",
        "/profile/education",
        {"qualification": "BSc", "status": "completed", "score": "70"},
    )
    assert r.status_code == 422
    assert "grading system" in r.text
    r = _req(client, t, "POST", "/profile/skills", {"name": "x", "is_admin": True})
    assert r.status_code == 422  # unknown fields rejected
    r = _req(client, t, "POST", "/profile/projects", {"name": "P", "url": "javascript:alert(1)"})
    assert r.status_code == 422


def test_users_cannot_touch_each_others_facts(client: TestClient, outbox: Outbox) -> None:
    ta = _user(client, outbox, "a@example.com")
    sid = _req(client, ta, "POST", "/profile/skills", {"name": "SQL"}).json()["id"]
    gid = _req(client, ta, "POST", "/goals", {"target_role": "Data Analyst"}).json()["id"]
    client.cookies.clear()
    tb = _user(client, outbox, "b@example.com")
    assert client.get(f"{API}/profile/skills").json() == []
    assert (
        _req(client, tb, "PATCH", f"/profile/skills/{sid}", {"level": "beginner"}).status_code
        == 404
    )
    assert _req(client, tb, "DELETE", f"/profile/skills/{sid}").status_code == 404
    assert client.get(f"{API}/profile/skills/{sid}/history").json() == []
    assert _req(client, tb, "POST", f"/goals/{gid}/primary").status_code == 404
    assert _req(client, tb, "DELETE", f"/goals/{gid}").status_code == 404
    # project → experience link must be the caller's own experience
    client.cookies.clear()
    ta = register_and_verify(client, outbox, "a2@example.com")
    eid = _req(
        client, ta, "POST", "/profile/experience", {"kind": "internship", "title": "Intern"}
    ).json()["id"]
    client.cookies.clear()
    tb = _user(client, outbox, "b2@example.com")
    r = _req(client, tb, "POST", "/profile/projects", {"name": "X", "experience_id": eid})
    assert r.status_code == 422


def test_edit_and_history(client: TestClient, outbox: Outbox) -> None:
    t = _user(client, outbox, "h@example.com")
    sid = _req(client, t, "POST", "/profile/skills", {"name": "Excel"}).json()["id"]
    r = _req(client, t, "PATCH", f"/profile/skills/{sid}", {"level": "intermediate"})
    assert r.status_code == 200 and r.json()["level"] == "intermediate"
    _req(client, t, "DELETE", f"/profile/skills/{sid}")
    hist = client.get(f"{API}/profile/skills/{sid}/history").json()
    assert [e["action"] for e in hist] == ["create", "update", "delete"]
    assert hist[1]["before"]["level"] is None and hist[1]["after"]["level"] == "intermediate"


def _propose(client: TestClient, kind: str, values: dict[str, Any], **kw: Any) -> Any:
    from app.db.session import new_session
    from app.domains.profile import service
    from app.domains.profile.models import SourceKind

    uid = _user_id(client)
    with new_session() as db:
        row = service.propose_fact(
            db,
            service.kind(kind),
            uid,
            values,
            source=kw.get("source", SourceKind.RESUME),
            source_ref=None,
            excerpt=kw.get("excerpt", "from resume"),
            confidence=kw.get("confidence", 0.7),
        )
        db.commit()
        return None if row is None else str(row.id)


def test_proposed_skill_never_confirmed_without_approval(
    client: TestClient, outbox: Outbox
) -> None:
    t = _user(client, outbox, "prop@example.com")
    pid = _propose(client, "skills", {"name": "Docker", "level": "advanced"})
    assert pid is not None
    # Not in the confirmed profile; not counted; not used by matching
    assert client.get(f"{API}/profile/skills?state=confirmed").json() == []
    prof = client.get(f"{API}/profile").json()
    assert prof["counts"]["skills"] == 0 and prof["pending_review"] == 1
    pending = client.get(f"{API}/profile/skills?state=proposed").json()
    # Never "advanced" from a document mention alone
    assert pending[0]["level"] == "intermediate"
    assert "level" in pending[0]["uncertain_fields"]
    assert pending[0]["evidence_level"] == "document"
    r = _req(client, t, "POST", f"/profile/skills/{pid}/decision", {"decision": "confirm"})
    assert r.status_code == 200 and r.json()["review_state"] == "confirmed"
    again = _req(client, t, "POST", f"/profile/skills/{pid}/decision", {"decision": "confirm"})
    assert again.status_code == 409


def test_rejected_proposal_stays_out(client: TestClient, outbox: Outbox) -> None:
    t = _user(client, outbox, "rej@example.com")
    pid = _propose(client, "skills", {"name": "Kotlin"})
    r = _req(client, t, "POST", f"/profile/skills/{pid}/decision", {"decision": "reject"})
    assert r.status_code == 200 and r.json() is None
    assert client.get(f"{API}/profile/skills").json() == []
    # The user can still add it manually later
    assert _req(client, t, "POST", "/profile/skills", {"name": "Kotlin"}).status_code == 201


def test_conflicting_extraction_never_overwrites_confirmed(
    client: TestClient, outbox: Outbox
) -> None:
    t = _user(client, outbox, "conf@example.com")
    eid = _req(
        client,
        t,
        "POST",
        "/profile/education",
        {
            "qualification": "B.Com",
            "institution": "XYZ College",
            "status": "completed",
            "grading_system": "percentage",
            "score": "72",
        },
    ).json()["id"]
    pid = _propose(
        client,
        "education",
        {
            "qualification": "B.Com",
            "institution": "XYZ College",
            "status": "completed",
            "grading_system": "percentage",
            "score": "78",
        },
    )
    assert pid is not None
    confirmed = client.get(f"{API}/profile/education?state=confirmed").json()
    assert confirmed[0]["score"] == "72"  # untouched
    pending = client.get(f"{API}/profile/education?state=proposed").json()
    assert pending[0]["conflicts_with"] == eid
    # Rejecting keeps the confirmed value
    _req(client, t, "POST", f"/profile/education/{pid}/decision", {"decision": "reject"})
    assert client.get(f"{API}/profile/education").json()[0]["score"] == "72"
    # An identical proposal is not re-suggested
    assert (
        _propose(
            client,
            "education",
            {
                "qualification": "B.Com",
                "institution": "XYZ College",
                "status": "completed",
                "grading_system": "percentage",
                "score": "72",
            },
        )
        is None
    )
    # Explicit confirmation of a conflicting proposal replaces the value, with history
    pid2 = _propose(
        client,
        "education",
        {
            "qualification": "B.Com",
            "institution": "XYZ College",
            "status": "completed",
            "grading_system": "percentage",
            "score": "78",
        },
    )
    r = _req(client, t, "POST", f"/profile/education/{pid2}/decision", {"decision": "confirm"})
    assert r.status_code == 200 and r.json()["id"] == eid and r.json()["score"] == "78"
    hist = client.get(f"{API}/profile/education/{eid}/history").json()
    assert hist[-1]["action"] == "replace" and hist[-1]["before"]["score"] == "72"
    assert len(client.get(f"{API}/profile/education").json()) == 1


def test_accept_with_edits_validates(client: TestClient, outbox: Outbox) -> None:
    t = _user(client, outbox, "edit@example.com")
    pid = _propose(client, "experience", {"kind": "internship", "title": "Data Intern"})
    bad = _req(
        client,
        t,
        "POST",
        f"/profile/experience/{pid}/decision",
        {"decision": "confirm", "edits": {"start_month": "2024-13"}},
    )
    assert bad.status_code == 422
    ok = _req(
        client,
        t,
        "POST",
        f"/profile/experience/{pid}/decision",
        {"decision": "confirm", "edits": {"start_month": "2024-01", "end_month": "2024-06"}},
    )
    assert ok.status_code == 200
    assert ok.json()["evidence_level"] == "declared"  # edited by the user


def test_profile_preferences_and_confirm(client: TestClient, outbox: Outbox) -> None:
    t = _user(client, outbox, "pref@example.com")
    r = _req(
        client,
        t,
        "PATCH",
        "/profile",
        {
            "target_cities": ["Pune", " pune ", "Bengaluru"],
            "work_modes": ["remote", "hybrid"],
            "open_to_relocation": False,
            "job_types": ["internship"],
            "onboarding_step": "goals",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["target_cities"] == ["Pune", "Bengaluru"]
    assert body["work_modes"] == ["remote", "hybrid"]
    assert "preferences" not in body["missing"]
    bad = _req(client, t, "PATCH", "/profile", {"work_modes": ["moon"]})
    assert bad.status_code == 422
    r = _req(client, t, "POST", "/profile/confirm")
    assert r.json()["confirmed_at"] is not None and r.json()["version"] == 2


def test_goals_primary_rules(client: TestClient, outbox: Outbox) -> None:
    t = _user(client, outbox, "goal@example.com")
    g1 = _req(client, t, "POST", "/goals", {"target_role": "Junior Data Analyst"}).json()
    assert g1["is_primary"] is True and g1["role_slug"] == "data-analyst"
    g2 = _req(client, t, "POST", "/goals", {"target_role": "Underwater Basket Weaver"}).json()
    assert g2["is_primary"] is False and g2["role_slug"] is None  # kept as typed
    assert (
        _req(client, t, "POST", "/goals", {"target_role": "junior  data analyst"}).status_code
        == 409
    )
    # Primary only changes on explicit request
    r = _req(client, t, "POST", f"/goals/{g2['id']}/primary")
    assert r.json()["is_primary"] is True
    goals = client.get(f"{API}/goals").json()
    assert [g["is_primary"] for g in goals] == [True, False]
    # Deleting the primary does not silently promote another
    _req(client, t, "DELETE", f"/goals/{g2['id']}")
    assert all(not g["is_primary"] for g in client.get(f"{API}/goals").json())


def test_concurrent_first_profile_reads_do_not_conflict(client: TestClient, outbox: Outbox) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from app.db.session import new_session
    from app.domains.profile import service

    _user(client, outbox, "race@example.com")
    uid = _user_id(client)

    def read(_: int) -> str:
        with new_session() as db:
            p = service.get_profile(db, uid)
            db.commit()
            return str(p.id)

    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = set(pool.map(read, range(12)))
    assert len(ids) == 1
