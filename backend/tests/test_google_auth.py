"""Sign in with Google (CLAUDE.md §5, §21). Google's token endpoint is mocked; nothing here
reaches the network."""

from __future__ import annotations

import base64
import json
import time
import urllib.parse
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import new_session
from app.domains.auth import google
from app.domains.auth.models import AuthIdentity, SecurityEvent, User
from tests.auth_helpers import API, STRONG, post, register_and_verify
from tests.conftest import Outbox

CLIENT_ID = "test-client.apps.googleusercontent.com"


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "google_client_id": CLIENT_ID,
            "google_client_secret": SecretStr("test-secret-not-real"),  # secret-scan: allow
        }
    )


def _b64(obj: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()


class FakeGoogle:
    """Stands in for Google's token endpoint and returns an ID token for ``claims``."""

    def __init__(self) -> None:
        self.claims: dict[str, Any] = {}
        self.forms: list[dict[str, str]] = []

    def __call__(self, form: dict[str, str]) -> dict[str, Any]:
        self.forms.append(form)
        token = ".".join([_b64({"alg": "RS256"}), _b64(self.claims), "sig"])
        return {"id_token": token, "access_token": "unused"}


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeGoogle]:
    f = FakeGoogle()
    monkeypatch.setattr(google, "_post_token", f)
    yield f


def _start(client: TestClient, **params: str) -> dict[str, str]:
    r = client.get(f"{API}/auth/google/start", params=params, follow_redirects=False)
    assert r.status_code == 303, r.text
    loc = r.headers["location"]
    assert loc.startswith(google.AUTH_URL)
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(loc).query).items()}


def _claims(q: dict[str, str], **over: Any) -> dict[str, Any]:
    now = int(time.time())
    base = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": "google-sub-1",
        "email": "asha@example.com",
        "email_verified": True,
        "name": "Asha",
        "iat": now,
        "exp": now + 3600,
        "nonce": q["nonce"],
    }
    return base | over


def _callback(client: TestClient, q: dict[str, str], code: str = "auth-code") -> Any:
    return client.get(
        f"{API}/auth/google/callback",
        params={"code": code, "state": q["state"]},
        follow_redirects=False,
    )


# ── configuration ─────────────────────────────────────────────────────────────────────────


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_hidden_and_refused_when_not_configured(client: TestClient, settings: Settings) -> None:
    settings.google_client_id = ""
    assert client.get(f"{API}/auth/providers").json() == {"google": False}
    r = client.get(f"{API}/auth/google/start", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/app/#/login?google=unavailable"


def test_safe_next_blocks_other_sites() -> None:
    assert google.safe_next("/settings") == "/settings"
    for bad in ("//evil.example", "https://evil.example", "/settings?x=1", "javascript:x", None):
        assert google.safe_next(bad) == "/dashboard"


# ── sign in ───────────────────────────────────────────────────────────────────────────────


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_new_user_signs_in_with_pkce_state_and_nonce(
    client: TestClient, settings: Settings, fake: FakeGoogle
) -> None:
    assert client.get(f"{API}/auth/providers").json() == {"google": True}
    q = _start(client, next="/profile")
    assert q["code_challenge_method"] == "S256" and q["scope"] == "openid email profile"
    assert q["redirect_uri"] == "http://testserver/api/v1/auth/google/callback"
    assert q["prompt"] == "select_account"
    fake.claims = _claims(q)
    r = _callback(client, q)
    assert r.status_code == 303 and r.headers["location"] == "/app/#/profile"
    # The token request carried the PKCE verifier and our secret, server to server.
    form = fake.forms[0]
    assert form["grant_type"] == "authorization_code" and len(form["code_verifier"]) > 40
    me = client.get(f"{API}/account/me").json()
    assert me["email"] == "asha@example.com" and me["email_verified"] is True
    assert me["has_password"] is False and me["display_name"] == "Asha"
    # The flow cookie is single use.
    again = _callback(client, q)
    assert again.headers["location"] == "/app/#/login?google=expired"


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({"aud": "someone-else.apps.googleusercontent.com"}, "rejected"),
        ({"iss": "https://evil.example"}, "rejected"),
        ({"exp": int(time.time()) - 3600}, "rejected"),
        ({"nonce": "replayed"}, "rejected"),
        ({"email_verified": False}, "unverified_email"),
    ],
)
def test_bad_id_tokens_are_refused(
    client: TestClient, settings: Settings, fake: FakeGoogle, over: dict[str, Any], reason: str
) -> None:
    q = _start(client)
    fake.claims = _claims(q, **over)
    r = _callback(client, q)
    assert r.headers["location"] == f"/app/#/login?google={reason}"
    assert client.get(f"{API}/account/me").status_code == 401
    with new_session() as db:
        assert db.scalar(select(User.id)) is None


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_state_mismatch_and_missing_cookie_are_refused(
    client: TestClient, settings: Settings, fake: FakeGoogle
) -> None:
    q = _start(client)
    fake.claims = _claims(q)
    r = client.get(
        f"{API}/auth/google/callback",
        params={"code": "c", "state": "forged"},
        follow_redirects=False,
    )
    assert r.headers["location"] == "/app/#/login?google=expired"
    client.cookies.clear()
    assert _callback(client, q).headers["location"] == "/app/#/login?google=expired"
    assert fake.forms == []  # never exchanged a code


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_cancel_on_google_page(client: TestClient, settings: Settings) -> None:
    q = _start(client)
    r = client.get(
        f"{API}/auth/google/callback",
        params={"error": "access_denied", "state": q["state"]},
        follow_redirects=False,
    )
    assert r.headers["location"] == "/app/#/login?google=cancelled"


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_links_existing_verified_account_and_reuses_identity(
    client: TestClient, settings: Settings, outbox: Outbox, fake: FakeGoogle
) -> None:
    register_and_verify(client, outbox, "asha@example.com")
    client.cookies.clear()
    q = _start(client)
    fake.claims = _claims(q, email="Asha@Example.com")
    assert _callback(client, q).headers["location"] == "/app/#/dashboard"
    me = client.get(f"{API}/account/me").json()
    assert me["has_password"] is True  # password still works too
    client.cookies.clear()
    # Same Google account again: same user, one identity row.
    q = _start(client)
    fake.claims = _claims(q, email="changed@example.com")
    _callback(client, q)
    with new_session() as db:
        assert len(db.scalars(select(User)).all()) == 1
        assert len(db.scalars(select(AuthIdentity)).all()) == 1


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_unverified_squatter_account_is_secured(
    client: TestClient, settings: Settings, fake: FakeGoogle
) -> None:
    # Someone registered the address with their own password but never verified it.
    r = post(client, "/auth/register", {"email": "asha@example.com", "password": STRONG})
    assert r.status_code == 202
    q = _start(client)
    fake.claims = _claims(q)
    _callback(client, q)
    with new_session() as db:
        user = db.scalar(select(User))
        assert user is not None and user.password_hash is None and user.is_verified
        events = db.scalars(select(SecurityEvent.event_type)).all()
    assert "unverified_account_secured" in events
    # The squatter's password no longer works.
    client.cookies.clear()
    r = post(client, "/auth/login", {"email": "asha@example.com", "password": STRONG})
    assert r.status_code == 401


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_email_linked_to_other_google_account_is_refused(
    client: TestClient, settings: Settings, fake: FakeGoogle
) -> None:
    q = _start(client)
    fake.claims = _claims(q)
    _callback(client, q)
    client.cookies.clear()
    q = _start(client)
    fake.claims = _claims(q, sub="google-sub-2")  # different Google account, same email
    assert _callback(client, q).headers["location"] == "/app/#/login?google=google_account_mismatch"


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_restricted_account_cannot_sign_in(
    client: TestClient, settings: Settings, fake: FakeGoogle
) -> None:
    q = _start(client)
    fake.claims = _claims(q)
    _callback(client, q)
    with new_session() as db:
        user = db.scalar(select(User))
        assert user is not None
        user.status = "restricted"
        db.commit()
    client.cookies.clear()
    q = _start(client)
    fake.claims = _claims(q)
    assert _callback(client, q).headers["location"] == "/app/#/login?google=account_restricted"


# ── reauthentication for Google-only accounts ─────────────────────────────────────────────


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_google_reauth_unlocks_account_deletion(
    client: TestClient, settings: Settings, fake: FakeGoogle
) -> None:
    q = _start(client)
    fake.claims = _claims(q)
    _callback(client, q)
    token = client.get(f"{API}/auth/csrf").json()["csrf_token"]

    def delete() -> Any:
        return client.post(
            f"{API}/account/delete", json={"confirm": "DELETE"}, headers={"x-csrf-token": token}
        )

    r = delete()
    assert r.status_code == 403 and r.json()["error"]["code"] == "reauth_required"

    # A different Google account can't confirm.
    q = _start(client, mode="reauth", next="/settings")
    fake.claims = _claims(q, sub="someone-else")
    r = _callback(client, q)
    assert r.headers["location"] == "/app/#/settings?reauth=failed"
    assert delete().status_code == 403

    q = _start(client, mode="reauth", next="/settings")
    fake.claims = _claims(q)
    r = _callback(client, q)
    assert r.headers["location"] == "/app/#/settings?reauth=google"
    assert delete().status_code == 200
    with new_session() as db:
        assert db.scalar(select(User.id)) is None


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_reauth_needs_a_session(client: TestClient, settings: Settings) -> None:
    r = client.get(f"{API}/auth/google/start", params={"mode": "reauth"}, follow_redirects=False)
    assert r.headers["location"] == "/app/#/login?google=expired"


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_password_accounts_still_need_their_password_to_delete(
    client: TestClient, settings: Settings, outbox: Outbox
) -> None:
    t = register_and_verify(client, outbox, "pw@example.com")
    r = client.post(
        f"{API}/account/delete", json={"confirm": "DELETE"}, headers={"x-csrf-token": t}
    )
    assert r.status_code == 422
