"""Global and contextual search (CLAUDE.md §3, §21): own records only, wildcards literal,
bounded results, scopes respected."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.auth_helpers import API, register_and_verify
from tests.conftest import Outbox

pytestmark = pytest.mark.usefixtures("clean_db")


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def _search(client: TestClient, token: str, q: str, scope: str = "all") -> dict[str, Any]:
    r = client.get(f"{API}/search", params={"q": q, "scope": scope})
    assert r.status_code == 200, r.text
    return r.json()


def test_search_requires_sign_in(client: TestClient) -> None:
    assert client.get(f"{API}/search", params={"q": "python"}).status_code == 401


def test_search_finds_own_records_across_areas(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "s1@example.com")
    _req(client, t, "POST", "/profile/skills", {"name": "Python"})
    _req(client, t, "POST", "/profile/projects", {"name": "Python scraper for prices"})
    _req(client, t, "POST", "/goals", {"target_role": "Data Analyst"})

    res = _search(client, t, "python")
    kinds = {r["kind"] for r in res["results"]}
    assert {"skill", "project"} <= kinds
    assert all(r["href"].startswith("#/") for r in res["results"])

    career = _search(client, t, "data analyst", scope="career")
    assert {r["kind"] for r in career["results"]} <= {"goal", "role", "skill"}
    assert any(r["kind"] == "goal" for r in career["results"])
    assert any(r["kind"] == "role" for r in career["results"])  # public catalogue

    assert _search(client, t, "python", scope="learning")["results"] == []


def test_search_never_returns_another_users_records(client: TestClient, outbox: Outbox) -> None:
    ta = register_and_verify(client, outbox, "s2@example.com")
    _req(client, ta, "POST", "/profile/skills", {"name": "Kubernetes"})
    _req(client, ta, "POST", "/goals", {"target_role": "Secret Platform Role"})
    client.cookies.clear()
    tb = register_and_verify(client, outbox, "s3@example.com")
    assert _search(client, tb, "kubernetes")["results"] == []
    assert _search(client, tb, "secret platform")["results"] == []


def test_wildcards_are_literal_and_short_queries_return_nothing(
    client: TestClient, outbox: Outbox
) -> None:
    t = register_and_verify(client, outbox, "s4@example.com")
    _req(client, t, "POST", "/profile/skills", {"name": "Excel"})
    assert _search(client, t, "%%")["results"] == []
    assert _search(client, t, "__")["results"] == []
    assert _search(client, t, "e")["results"] == []  # below the minimum length
    assert client.get(f"{API}/search", params={"q": "x", "scope": "everything"}).status_code == 422


def test_results_are_bounded(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "s5@example.com")
    for i in range(8):
        _req(client, t, "POST", "/profile/skills", {"name": f"Toolkit {i}"})
    res = _search(client, t, "toolkit", scope="profile")
    assert len(res["results"]) == 5 and res["truncated"] is True
