"""Authentication, sessions, CSRF, anti-enumeration and account security (CLAUDE.md §5)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from app.core.config import Settings
from app.db.session import new_session
from app.domains.auth.models import OneTimeToken, SecurityEvent, User, UserSession
from tests.auth_helpers import API, STRONG, csrf, post, register_and_verify
from tests.conftest import Outbox

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]

EMAIL = "asha@example.com"


def _fresh(client: TestClient) -> TestClient:
    client.cookies.clear()
    return client


# --- Registration and verification ---------------------------------------------------------


def test_register_verify_signs_in(client: TestClient, outbox: Outbox) -> None:
    r = post(client, "/auth/register", {"email": EMAIL, "password": STRONG, "display_name": "Asha"})
    assert r.status_code == 202
    assert len(outbox.to(EMAIL)) == 1
    link = outbox.to(EMAIL)[0].text
    assert "http://testserver/app/#/verify?token=" in link  # token in fragment, not query

    r = post(client, "/auth/verify-email", {"token": outbox.last_token(EMAIL)})
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["email"] == EMAIL and body["user"]["email_verified"] is True
    assert body["csrf_token"]
    me = client.get(f"{API}/account/me")
    assert me.status_code == 200 and me.json()["display_name"] == "Asha"


def test_cannot_login_before_verification(client: TestClient, outbox: Outbox) -> None:
    post(client, "/auth/register", {"email": EMAIL, "password": STRONG})
    r = post(client, "/auth/login", {"email": EMAIL, "password": STRONG})
    assert r.status_code == 401


def test_verification_link_is_single_use(client: TestClient, outbox: Outbox) -> None:
    post(client, "/auth/register", {"email": EMAIL, "password": STRONG})
    token = outbox.last_token(EMAIL)
    assert post(client, "/auth/verify-email", {"token": token}).status_code == 200
    _fresh(client)
    r = post(client, "/auth/verify-email", {"token": token})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_token"


def test_expired_verification_link_rejected(client: TestClient, outbox: Outbox) -> None:
    post(client, "/auth/register", {"email": EMAIL, "password": STRONG})
    with new_session() as db:
        db.execute(update(OneTimeToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        db.commit()
    r = post(client, "/auth/verify-email", {"token": outbox.last_token(EMAIL)})
    assert r.status_code == 400


def test_register_existing_account_is_indistinguishable(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, EMAIL)
    _fresh(client)
    new = post(
        client, "/auth/register", {"email": EMAIL.upper(), "password": "another long passphrase"}
    )
    first = post(client, "/auth/register", {"email": "new@example.com", "password": STRONG})
    assert new.status_code == first.status_code == 202
    assert new.json() == first.json()
    # Owner is told by email; the password did NOT change.
    assert "already have an" in outbox.to(EMAIL)[-1].text
    assert post(client, "/auth/login", {"email": EMAIL, "password": STRONG}).status_code == 200
    _fresh(client)
    bad = post(client, "/auth/login", {"email": EMAIL, "password": "another long passphrase"})
    assert bad.status_code == 401


def test_account_pre_hijacking_prevented(client: TestClient, outbox: Outbox) -> None:
    """An attacker pre-registers the victim's email; the victim's later sign-up wins."""
    attacker_pw, victim_pw = "attacker chosen passphrase", "victim chosen passphrase"
    post(client, "/auth/register", {"email": EMAIL, "password": attacker_pw})
    attacker_token = outbox.last_token(EMAIL)
    post(client, "/auth/register", {"email": EMAIL, "password": victim_pw})
    victim_token = outbox.last_token(EMAIL)
    assert post(client, "/auth/verify-email", {"token": attacker_token}).status_code == 400
    assert post(client, "/auth/verify-email", {"token": victim_token}).status_code == 200
    _fresh(client)
    assert post(client, "/auth/login", {"email": EMAIL, "password": attacker_pw}).status_code == 401
    assert post(client, "/auth/login", {"email": EMAIL, "password": victim_pw}).status_code == 200


def test_weak_password_rejected_without_echo(client: TestClient, outbox: Outbox) -> None:
    r = post(client, "/auth/register", {"email": EMAIL, "password": "short"})
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["details"][0]["field"] == "password"
    assert "short" not in r.text.replace("Use at least", "")
    assert outbox.messages == []
    r = post(
        client, "/auth/register", {"email": "asha.k@example.com", "password": "asha.k-is-great"}
    )
    assert r.status_code == 422  # contains the email's local part


def test_resend_verification_keeps_bound_password(client: TestClient, outbox: Outbox) -> None:
    post(client, "/auth/register", {"email": EMAIL, "password": STRONG})
    old = outbox.last_token(EMAIL)
    assert post(client, "/auth/resend-verification", {"email": EMAIL}).status_code == 202
    new = outbox.last_token(EMAIL)
    assert new != old
    assert post(client, "/auth/verify-email", {"token": old}).status_code == 400
    assert post(client, "/auth/verify-email", {"token": new}).status_code == 200
    _fresh(client)
    assert post(client, "/auth/login", {"email": EMAIL, "password": STRONG}).status_code == 200


def test_resend_for_unknown_email_is_silent(client: TestClient, outbox: Outbox) -> None:
    r = post(client, "/auth/resend-verification", {"email": "nobody@example.com"})
    assert r.status_code == 202 and outbox.messages == []


# --- Login ---------------------------------------------------------------------------------


def test_login_failures_are_identical(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, EMAIL)
    _fresh(client)
    wrong_pw = post(client, "/auth/login", {"email": EMAIL, "password": "wrong password here"})
    unknown = post(
        client, "/auth/login", {"email": "ghost@example.com", "password": "whatever pass"}
    )
    assert wrong_pw.status_code == unknown.status_code == 401
    strip = lambda r: {k: v for k, v in r.json()["error"].items() if k != "request_id"}  # noqa: E731
    assert strip(wrong_pw) == strip(unknown)


def test_login_rate_limited_per_account(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, EMAIL)
    _fresh(client)
    token = csrf(client)
    codes = [
        post(
            client, "/auth/login", {"email": EMAIL, "password": "nope nope nope"}, token
        ).status_code
        for _ in range(11)
    ]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    # Even the correct password is refused while limited.
    assert (
        post(client, "/auth/login", {"email": EMAIL, "password": STRONG}, token).status_code == 429
    )


def test_restricted_account_cannot_sign_in(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, EMAIL)
    with new_session() as db:
        db.execute(update(User).values(status="restricted"))
        db.commit()
    assert client.get(f"{API}/account/me").status_code == 401  # existing session stops working
    _fresh(client)
    r = post(client, "/auth/login", {"email": EMAIL, "password": STRONG})
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_restricted"


# --- Sessions and cookies ------------------------------------------------------------------


def test_session_cookie_flags(client: TestClient, outbox: Outbox) -> None:
    post(client, "/auth/register", {"email": EMAIL, "password": STRONG})
    r = post(client, "/auth/verify-email", {"token": outbox.last_token(EMAIL)})
    cookies = r.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith("ultron_session="))
    lowered = session_cookie.lower()
    assert "httponly" in lowered and "samesite=lax" in lowered and "path=/" in lowered


def test_production_uses_secure_host_prefixed_cookies() -> None:
    from app.domains.auth.deps import csrf_cookie_name, session_cookie_name

    prod = Settings(
        environment="production",  # type: ignore[arg-type]
        secret_key="x" * 40,  # type: ignore[arg-type]
        database_url="postgresql+psycopg://u@h/d",  # type: ignore[arg-type]
        public_base_url="https://ultron.example",
    )
    assert prod.cookie_secure
    assert session_cookie_name(prod).startswith("__Host-")
    assert csrf_cookie_name(prod).startswith("__Host-")


def test_logout_revokes_session(client: TestClient, outbox: Outbox) -> None:
    token = register_and_verify(client, outbox, EMAIL)
    session_cookie = client.cookies.get("ultron_session")
    assert post(client, "/auth/logout", token=token).status_code == 200
    assert client.get(f"{API}/account/me").status_code == 401
    client.cookies.set("ultron_session", session_cookie or "")  # replaying the old cookie fails
    assert client.get(f"{API}/account/me").status_code == 401


def test_expired_and_idle_sessions_rejected(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, EMAIL)
    with new_session() as db:
        db.execute(update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        db.commit()
    assert client.get(f"{API}/account/me").status_code == 401

    _fresh(client)
    post(client, "/auth/login", {"email": EMAIL, "password": STRONG})
    with new_session() as db:
        db.execute(
            update(UserSession)
            .where(UserSession.revoked_at.is_(None))
            .values(last_seen_at=datetime.now(UTC) - timedelta(days=8))
        )
        db.commit()
    assert client.get(f"{API}/account/me").status_code == 401


def test_unauthenticated_access_rejected(client: TestClient) -> None:
    r = client.get(f"{API}/account/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"


# --- CSRF ----------------------------------------------------------------------------------


def test_state_change_requires_csrf(client: TestClient, outbox: Outbox) -> None:
    csrf(client)
    r = client.post(f"{API}/auth/login", json={"email": EMAIL, "password": STRONG})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    r = client.post(
        f"{API}/auth/login",
        json={"email": EMAIL, "password": STRONG},
        headers={"x-csrf-token": "forged-value-forged-value"},
    )
    assert r.status_code == 403


def test_pre_login_csrf_token_invalid_after_login(client: TestClient, outbox: Outbox) -> None:
    """A token planted before login cannot be used on the authenticated session."""
    anon_token = csrf(client)
    register_and_verify(client, outbox, EMAIL)
    client.cookies.set("ultron_csrf", anon_token)
    r = client.patch(
        f"{API}/account/me", json={"display_name": "x"}, headers={"x-csrf-token": anon_token}
    )
    assert r.status_code == 403


def test_csrf_token_from_login_works(client: TestClient, outbox: Outbox) -> None:
    token = register_and_verify(client, outbox, EMAIL)
    r = client.patch(
        f"{API}/account/me", json={"display_name": "Asha K"}, headers={"x-csrf-token": token}
    )
    assert r.status_code == 200 and r.json()["display_name"] == "Asha K"


# --- Password reset and change -------------------------------------------------------------


def test_password_reset_flow(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, EMAIL)
    old_cookie = client.cookies.get("ultron_session")
    _fresh(client)
    assert post(client, "/auth/password/forgot", {"email": EMAIL}).status_code == 202
    token = outbox.last_token(EMAIL)
    assert "/app/#/reset?token=" in outbox.to(EMAIL)[-1].text
    new_pw = "a brand new passphrase"
    r = post(client, "/auth/password/reset", {"token": token, "password": new_pw})
    assert r.status_code == 200
    # Old sessions are revoked; old password no longer works; token is single use.
    _fresh(client).cookies.set("ultron_session", old_cookie or "")
    assert client.get(f"{API}/account/me").status_code == 401
    _fresh(client)
    assert post(client, "/auth/login", {"email": EMAIL, "password": STRONG}).status_code == 401
    assert post(client, "/auth/login", {"email": EMAIL, "password": new_pw}).status_code == 200
    _fresh(client)
    assert (
        post(
            client, "/auth/password/reset", {"token": token, "password": "yet another phrase"}
        ).status_code
        == 400
    )


def test_reset_with_weak_password_keeps_token_usable(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, EMAIL)
    _fresh(client)
    post(client, "/auth/password/forgot", {"email": EMAIL})
    token = outbox.last_token(EMAIL)
    assert (
        post(client, "/auth/password/reset", {"token": token, "password": "weak"}).status_code
        == 422
    )
    assert (
        post(
            client, "/auth/password/reset", {"token": token, "password": "now a strong one"}
        ).status_code
        == 200
    )


def test_forgot_password_unknown_email_is_silent(client: TestClient, outbox: Outbox) -> None:
    known = post(client, "/auth/password/forgot", {"email": "ghost@example.com"})
    assert known.status_code == 202 and outbox.messages == []


def test_change_password_requires_current_and_revokes_others(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    from app.main import create_app

    token = register_and_verify(client, outbox, EMAIL)
    with TestClient(create_app(settings)) as other:
        post(other, "/auth/login", {"email": EMAIL, "password": STRONG})
        assert other.get(f"{API}/account/me").status_code == 200
        r = client.post(
            f"{API}/account/password",
            json={"current_password": "wrong one entirely", "new_password": "new strong phrase"},
            headers={"x-csrf-token": token},
        )
        assert r.status_code == 401
        r = client.post(
            f"{API}/account/password",
            json={"current_password": STRONG, "new_password": "new strong phrase"},
            headers={"x-csrf-token": token},
        )
        assert r.status_code == 200
        assert other.get(f"{API}/account/me").status_code == 401  # other device signed out
        assert client.get(f"{API}/account/me").status_code == 200  # this device stays


# --- Session management and ownership ------------------------------------------------------


def test_sessions_list_and_cross_user_revocation_blocked(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    from app.main import create_app

    token_a = register_and_verify(client, outbox, EMAIL)
    sessions_a = client.get(f"{API}/account/sessions").json()
    assert len(sessions_a) == 1 and sessions_a[0]["current"] is True
    with TestClient(create_app(settings)) as b:
        token_b = register_and_verify(b, outbox, "bala@example.com")
        b_session_id = b.get(f"{API}/account/sessions").json()[0]["id"]
        # User A tries to revoke User B's session: indistinguishable from "not found".
        r = client.delete(
            f"{API}/account/sessions/{b_session_id}", headers={"x-csrf-token": token_a}
        )
        assert r.status_code == 404
        assert b.get(f"{API}/account/me").status_code == 200
        assert token_b


def test_revoke_other_sessions(client: TestClient, outbox: Outbox, settings: Settings) -> None:
    from app.main import create_app

    token = register_and_verify(client, outbox, EMAIL)
    with TestClient(create_app(settings)) as other:
        post(other, "/auth/login", {"email": EMAIL, "password": STRONG})
        r = client.post(f"{API}/account/sessions/revoke-others", headers={"x-csrf-token": token})
        assert r.status_code == 200 and "1 other device" in r.json()["message"]
        assert other.get(f"{API}/account/me").status_code == 401


def test_reauthentication(client: TestClient, outbox: Outbox) -> None:
    token = register_and_verify(client, outbox, EMAIL)
    h = {"x-csrf-token": token}
    assert (
        client.post(
            f"{API}/account/reauth", json={"password": "wrong password"}, headers=h
        ).status_code
        == 401
    )
    assert (
        client.post(f"{API}/account/reauth", json={"password": STRONG}, headers=h).status_code
        == 200
    )
    with new_session() as db:
        s = db.scalar(select(UserSession).where(UserSession.revoked_at.is_(None)))
        assert s is not None and s.reauthenticated_at is not None


# --- Privacy of stored data ----------------------------------------------------------------


def test_no_secrets_stored_in_plaintext(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, EMAIL)
    post(client, "/auth/login", {"email": EMAIL, "password": "wrong password!!"})
    with new_session() as db:
        user = db.scalar(select(User))
        assert user is not None and user.password_hash is not None
        assert user.password_hash.startswith("$argon2id$") and STRONG not in user.password_hash
        dump = db.execute(
            text(
                "SELECT string_agg(t::text, '|') FROM ("
                " SELECT row_to_json(e)::text AS t FROM security_events e"
                " UNION ALL SELECT row_to_json(d)::text FROM email_deliveries d"
                " UNION ALL SELECT row_to_json(s)::text FROM user_sessions s"
                " UNION ALL SELECT row_to_json(o)::text FROM one_time_tokens o) x"
            )
        ).scalar_one()
        assert STRONG not in dump and "wrong password" not in dump
        assert "127.0.0.1" not in dump and "testclient" not in dump.split("user_agent")[0]
        assert "token=" not in dump  # email links are never stored
        events = {e.event_type for e in db.scalars(select(SecurityEvent))}
        assert {"register_requested", "email_verified", "login_failed"} <= events
