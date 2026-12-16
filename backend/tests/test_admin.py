"""Admin Console (CLAUDE.md §16, §17, §21): server-side least privilege, reauthentication for
sensitive actions, tamper-evident audit, provider kill switch, no private content exposed."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.db.session import new_session
from app.domains.admin import cli, service
from app.domains.admin.models import AdminAuditEvent
from app.domains.auth.models import User
from app.providers import guard
from app.providers.registry import (
    Capability,
    Cost,
    PrivacyReview,
    ProviderEntry,
    ProviderRegistry,
    ProviderUnavailableError,
    Status,
)
from tests.auth_helpers import API, STRONG, register_and_verify
from tests.conftest import Outbox

pytestmark = pytest.mark.usefixtures("clean_db")


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def _grant(email: str, *perms: str) -> None:
    args = ["grant", "--email", email]
    for p in perms:
        args += ["--perm", p]
    assert cli.main(args) == 0


def test_no_public_admin_and_least_privilege(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "user@example.com")
    # Ordinary users don't even learn the console exists.
    for path in ("/admin/me", "/admin/overview", "/admin/users", "/admin/system", "/admin/audit"):
        assert _req(client, t, "GET", path).status_code == 404, path
    # There is no way to become admin through the API.
    assert _req(client, t, "PATCH", "/account", {"role": "admin"}).status_code in (404, 405, 422)

    client.cookies.clear()
    t = register_and_verify(client, outbox, "support@example.com")
    _grant("support@example.com", "support.manage")
    me = _req(client, t, "GET", "/admin/me").json()
    assert me["permissions"] == ["support.manage"]
    assert _req(client, t, "GET", "/admin/feedback").status_code == 200
    for path in (
        "/admin/users",
        "/admin/providers",
        "/admin/sources",
        "/admin/security",
        "/admin/system",
        "/admin/audit",
    ):
        assert _req(client, t, "GET", path).status_code == 403, path
    assert cli.main(["grant", "--email", "nobody@example.com", "--perm", "all"]) == 2
    assert cli.main(["grant", "--email", "support@example.com", "--perm", "root"]) == 2


def test_restriction_needs_reauth_and_is_audited(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, "victim@example.com")
    t_v = _req  # keep reference for clarity
    victim_client_cookies = dict(client.cookies)
    client.cookies.clear()
    t = register_and_verify(client, outbox, "ops@example.com")
    _grant("ops@example.com", "users.read", "users.restrict", "audit.read")
    users = _req(client, t, "GET", "/admin/users?q=victim").json()
    assert users["total"] == 1
    vid = users["users"][0]["id"]
    detail = _req(client, t, "GET", f"/admin/users/{vid}").json()
    # Counts only; no private content fields anywhere.
    assert set(detail["usage"]) == {"resumes", "interviews", "learning_documents"}
    for banned in ("password", "resume_text", "transcript", "answer", "csrf", "token"):
        assert banned not in str(detail).lower()

    r = _req(client, t, "POST", f"/admin/users/{vid}/restrict", {"reason": "spam reports"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "reauth_required"
    assert _req(client, t, "POST", "/account/reauth", {"password": STRONG}).status_code == 200
    r = _req(client, t, "POST", f"/admin/users/{vid}/restrict", {"reason": "spam reports"})
    assert r.status_code == 200 and r.json()["status"] == "restricted"
    assert r.json()["active_sessions"] == 0  # sessions revoked
    # The restricted user's old session no longer works.
    client.cookies.clear()
    for k, v in victim_client_cookies.items():
        client.cookies.set(k, v)
    assert client.get(f"{API}/profile").status_code == 401
    del t_v

    # Admin accounts and self can't be restricted from the console.
    client.cookies.clear()
    t = register_and_verify(client, outbox, "ops2@example.com")
    _grant("ops2@example.com", "users.read", "users.restrict", "audit.read")
    _req(client, t, "POST", "/account/reauth", {"password": STRONG})
    with new_session() as db:
        ops = db.scalar(select(User).where(User.email == "ops@example.com"))
        me = db.scalar(select(User).where(User.email == "ops2@example.com"))
        assert ops is not None and me is not None
        ops_id, me_id = ops.id, me.id
    assert (
        _req(
            client, t, "POST", f"/admin/users/{ops_id}/restrict", {"reason": "test it"}
        ).status_code
        == 409
    )
    assert (
        _req(client, t, "POST", f"/admin/users/{me_id}/restrict", {"reason": "test it"}).status_code
        == 409
    )

    audit = _req(client, t, "GET", "/admin/audit").json()
    assert audit["integrity"]["ok"] is True
    actions = [e["action"] for e in audit["events"]]
    assert "user.restrict" in actions and actions.count("admin.grant") >= 2


def test_audit_log_is_append_only_and_tamper_evident() -> None:
    with new_session() as db:
        service.audit(db, "cli", "test.one", None, None, {"a": 1})
        service.audit(db, "cli", "test.two", None, None, {"b": 2})
        db.commit()
        assert service.verify_chain(db)["ok"] is True
        with pytest.raises(DBAPIError):
            db.execute(text("UPDATE admin_audit_events SET action = 'x'"))
        db.rollback()
        with pytest.raises(DBAPIError):
            db.execute(text("DELETE FROM admin_audit_events"))
        db.rollback()
        # Simulate tampering that bypasses the trigger (e.g. a superuser): detection still works.
        db.execute(text("ALTER TABLE admin_audit_events DISABLE TRIGGER admin_audit_guard"))
        db.execute(
            text("UPDATE admin_audit_events SET details = '{\"a\": 9}' WHERE action = 'test.one'")
        )
        db.execute(text("ALTER TABLE admin_audit_events ENABLE TRIGGER admin_audit_guard"))
        db.commit()
        r = service.verify_chain(db)
        assert r["ok"] is False and r["broken_at_seq"] == db.scalar(
            select(AdminAuditEvent.seq).where(AdminAuditEvent.action == "test.one")
        )


def test_provider_kill_switch_stops_calls(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "prov@example.com")
    _grant("prov@example.com", "providers.read", "providers.manage")
    _req(client, t, "POST", "/account/reauth", {"password": STRONG})
    listed = _req(client, t, "GET", "/admin/providers").json()
    assert {p["id"] for p in listed} >= {"groq", "browser-on-device-speech"}
    assert all("key" not in k.lower() or k == "api_key_configured" for p in listed for k in p)
    r = _req(client, t, "POST", "/admin/providers/groq", {"disabled": True, "reason": "incident 1"})
    assert r.status_code == 200
    assert next(p for p in r.json() if p["id"] == "groq")["admin_disabled"] is True
    assert (
        _req(
            client, t, "POST", "/admin/providers/nope", {"disabled": True, "reason": "x x x"}
        ).status_code
        == 404
    )

    # A provider that would otherwise be usable is refused once disabled, and never called.
    entry = ProviderEntry(
        id="groq",
        name="test",
        capabilities=frozenset({Capability.LLM}),
        status=Status.APPROVED,
        cost=Cost.FREE,
        privacy=PrivacyReview(
            trains_on_inputs=False, default_retention="none", processing_region="x", passed=True
        ),
        decision_record="docs/decisions/x.md",
        evidence_date=__import__("datetime").date(2026, 12, 1),
    )
    reg = ProviderRegistry([entry], settings)
    called = []
    with new_session() as db, pytest.raises(ProviderUnavailableError, match="administrator"):
        guard.guarded_call(
            db,
            provider_id="groq",
            capability=Capability.LLM,
            feature="t",
            fn=lambda: called.append(1),
            registry=reg,
        )
    assert called == []


def test_feedback_flow(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "fb@example.com")
    r = _req(
        client,
        t,
        "POST",
        "/feedback",
        {
            "category": "bug",
            "message": "The report page froze.",
            "route": "#/interview/report",
            "request_id": "abc-123",
        },
    )
    assert r.status_code == 201
    assert "diagnostics" not in r.json()  # users see their message, not internal fields
    assert (
        _req(client, t, "POST", "/feedback", {"category": "bug", "message": "x"}).status_code == 422
    )
    assert (
        _req(
            client,
            t,
            "POST",
            "/feedback",
            {"category": "bug", "message": "hello there", "route": "javascript:alert(1)"},
        ).status_code
        == 422
    )
    assert len(_req(client, t, "GET", "/feedback").json()) == 1

    client.cookies.clear()
    t2 = register_and_verify(client, outbox, "help@example.com")
    _grant("help@example.com", "support.manage")
    assert _req(client, t2, "GET", "/feedback").json() == []  # own feedback only
    items = _req(client, t2, "GET", "/admin/feedback").json()
    assert items[0]["diagnostics"] == {"route": "#/interview/report", "request_id": "abc-123"}
    upd = _req(
        client,
        t2,
        "PATCH",
        f"/admin/feedback/{items[0]['id']}",
        {"status": "resolved", "admin_note": "fixed"},
    )
    assert upd.status_code == 200 and upd.json()["status"] == "resolved"


def test_system_and_overview_are_real(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "sys@example.com")
    _grant("sys@example.com", "system.read", "security.read", "sources.read")
    s = _req(client, t, "GET", "/admin/system").json()
    assert s["database"]["size_bytes"] > 0
    assert s["backups"]["configured"] is False  # not claimed until Phase 5
    assert set(s["queue"]) >= {"queued", "running", "dead"}
    ov = _req(client, t, "GET", "/admin/overview").json()
    assert ov["users"]["total"] == 1
    assert _req(client, t, "GET", "/admin/sources").json() == []
    ev = _req(client, t, "GET", "/admin/security").json()
    assert any(e["type"] for e in ev)
