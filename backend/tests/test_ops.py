"""Service status, maintenance mode, incident response and in-app notifications
(CLAUDE.md §16 incidents, §17 maintenance, §19 notifications)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import jobs
from app.core.config import Settings
from app.db.session import new_session
from app.domains.admin import cli
from app.domains.admin.models import AdminAuditEvent
from app.domains.auth.models import UserSession
from app.domains.resume import tasks as _resume_tasks  # noqa: F401 — registers the job handler
from tests.auth_helpers import API, STRONG, register_and_verify
from tests.conftest import Outbox

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def _admin(client: TestClient, outbox: Outbox, email: str = "ops@example.com") -> str:
    t = register_and_verify(client, outbox, email)
    assert cli.main(["grant", "--email", email, "--perm", "all"]) == 0
    assert _req(client, t, "POST", "/account/reauth", {"password": STRONG}).status_code == 200
    return t


def test_status_is_public_and_incidents_need_permission(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    assert client.get(f"{API}/status").json() == {"maintenance": False, "incidents": []}
    t = register_and_verify(client, outbox, "plain@example.com")
    body = {"feature": "voice", "status": "degraded", "message": "Voice is slower than usual."}
    assert _req(client, t, "POST", "/admin/incidents", body).status_code == 404

    from app.main import create_app

    with TestClient(create_app(settings)) as admin:
        ta = _admin(admin, outbox)
        r = _req(admin, ta, "POST", "/admin/incidents", body)
        assert r.status_code == 201, r.text
        iid = r.json()["id"]
        status = client.get(f"{API}/status").json()
        assert status["incidents"][0]["feature_label"] == "Voice interviews"
        assert status["maintenance"] is False
        r = _req(admin, ta, "PATCH", f"/admin/incidents/{iid}", {"action": "resolve"})
        assert r.json()["resolved_at"]
        again = _req(admin, ta, "PATCH", f"/admin/incidents/{iid}", {"action": "resolve"})
        assert again.status_code == 409
    assert client.get(f"{API}/status").json()["incidents"] == []
    with new_session() as db:
        actions = db.scalars(select(AdminAuditEvent.action)).all()
        assert actions.count("incident.open") == 1 and actions.count("incident.update") == 1


def test_maintenance_pauses_changes_but_not_reading_or_admins(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "reader@example.com")
    from app.main import create_app

    with TestClient(create_app(settings)) as admin:
        ta = _admin(admin, outbox)
        iid = _req(
            admin,
            ta,
            "POST",
            "/admin/incidents",
            {"feature": "all", "status": "maintenance", "message": "Database upgrade until 10:00."},
        ).json()["id"]
        assert client.get(f"{API}/status").json()["maintenance"] is True

        blocked = _req(client, t, "PUT", "/account/retention", {"practice_days": 30})
        assert blocked.status_code == 503
        assert blocked.json()["error"]["code"] == "maintenance"
        assert client.get(f"{API}/account/me").status_code == 200  # reading still works
        # Admins can still work (and end the maintenance).
        assert (
            _req(admin, ta, "PUT", "/account/retention", {"practice_days": 30}).status_code == 200
        )
        _req(admin, ta, "PATCH", f"/admin/incidents/{iid}", {"action": "resolve"})
    ok = _req(client, t, "PUT", "/account/retention", {"practice_days": 30})
    assert ok.status_code == 200


def test_notifications_from_own_records_with_dismiss_and_prefs(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "n@example.com")
    assert _req(client, t, "GET", "/notifications").json()["items"] == []

    # A second sign-in elsewhere shows as a security notice on this device.
    from app.main import create_app

    with TestClient(create_app(settings)) as other:
        csrf = other.get(f"{API}/auth/csrf").json()["csrf_token"]
        r = other.post(
            f"{API}/auth/login",
            json={"email": "n@example.com", "password": STRONG},
            headers={"x-csrf-token": csrf},
        )
        assert r.status_code == 200
    # Resume suggestions waiting for review.
    up = client.post(
        f"{API}/resumes",
        files={"file": ("cv.txt", b"Skills: Python, SQL\n", "text/plain")},
        headers={"x-csrf-token": t},
    )
    assert up.status_code in (201, 202), up.text
    with new_session() as db:
        jobs.drain(db)

    items = _req(client, t, "GET", "/notifications").json()["items"]
    cats = sorted(i["category"] for i in items)
    assert cats == ["profile", "security"]
    for i in items:
        assert "n@example.com" not in i["public_title"] and "cv.txt" not in i["public_title"]
        assert i["link"].startswith("#/")

    sign_in = next(i for i in items if i["category"] == "security")
    r = _req(client, t, "POST", "/notifications/dismiss", {"ids": [sign_in["id"]]})
    assert r.status_code == 200
    left = _req(client, t, "GET", "/notifications").json()["items"]
    assert [i["category"] for i in left] == ["profile"]

    prefs = _req(
        client,
        t,
        "PUT",
        "/notifications/preferences",
        {
            "categories": {"learning": False},
            "browser": True,
            "quiet_hours": {"start": "22:00", "end": "07:00"},
        },
    ).json()
    assert prefs["categories"]["learning"] is False and prefs["categories"]["security"] is True
    assert prefs["browser"] is True and prefs["quiet_hours"] == {"start": "22:00", "end": "07:00"}
    bad = _req(
        client,
        t,
        "PUT",
        "/notifications/preferences",
        {"quiet_hours": {"start": "25:00", "end": "07:00"}},
    )
    assert bad.status_code == 422
    unknown = _req(client, t, "PUT", "/notifications/preferences", {"categories": {"ads": True}})
    assert unknown.status_code == 422

    # Another account sees none of this.
    with TestClient(create_app(settings)) as b:
        tb = register_and_verify(b, outbox, "b@example.com")
        assert _req(b, tb, "GET", "/notifications").json()["items"] == []


def test_incident_cli_revokes_sessions_with_audit(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, "s1@example.com")
    client.cookies.clear()
    register_and_verify(client, outbox, "s2@example.com")
    assert cli.main(["revoke-sessions", "--email", "s1@example.com", "--reason", "test"]) == 0
    assert client.get(f"{API}/account/me").status_code == 200  # s2 still signed in
    assert cli.main(["revoke-sessions", "--all-users", "--reason", "drill"]) == 0
    assert client.get(f"{API}/account/me").status_code == 401
    with new_session() as db:
        assert db.scalars(select(UserSession).where(UserSession.revoked_at.is_(None))).all() == []
        events = db.scalars(
            select(AdminAuditEvent).where(AdminAuditEvent.action == "sessions.revoke")
        ).all()
        assert [e.target_type for e in events] == ["user", "all_users"]
        assert events[1].details["reason"] == "drill"
