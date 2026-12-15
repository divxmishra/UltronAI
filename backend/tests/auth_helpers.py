from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import Outbox

STRONG = "correct horse battery staple"
API = "/api/v1"


def csrf(client: TestClient) -> str:
    return str(client.get(f"{API}/auth/csrf").json()["csrf_token"])


def post(client: TestClient, path: str, json: Any = None, token: str | None = None) -> Any:
    return client.post(f"{API}{path}", json=json, headers={"x-csrf-token": token or csrf(client)})


def register_and_verify(
    client: TestClient, outbox: Outbox, email: str, password: str = STRONG
) -> str:
    """Create a verified, signed-in account. Returns the session CSRF token."""
    r = post(client, "/auth/register", {"email": email, "password": password})
    assert r.status_code == 202, r.text
    r = post(client, "/auth/verify-email", {"token": outbox.last_token(email)})
    assert r.status_code == 200, r.text
    return str(r.json()["csrf_token"])
