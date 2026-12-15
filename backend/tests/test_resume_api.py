"""Resume upload → background extraction → review → delete (CLAUDE.md §6, §16, §21)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core import jobs
from app.core.config import Settings
from app.db.session import new_session
from app.domains.resume import tasks
from tests import doc_fixtures as fx
from tests.auth_helpers import API, register_and_verify
from tests.conftest import Outbox

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]


@pytest.fixture
def settings(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Settings]:
    s = settings.model_copy(update={"storage_dir": tmp_path / "storage"})
    # The worker reads global settings; point it at the same private directory.
    from app.core import config

    monkeypatch.setattr(config, "get_settings", lambda: s)
    monkeypatch.setattr(tasks, "get_settings", lambda: s)
    yield s


def _upload(client: TestClient, token: str, data: bytes, name: str, **form: Any) -> Any:
    return client.post(
        f"{API}/resumes",
        files={"file": (name, data, "application/octet-stream")},
        data=form,
        headers={"x-csrf-token": token},
    )


def _drain() -> None:
    with new_session() as db:
        jobs.drain(db)


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def test_upload_requires_auth_and_csrf(client: TestClient, outbox: Outbox) -> None:
    r = client.post(f"{API}/resumes", files={"file": ("a.txt", b"x", "text/plain")})
    assert r.status_code == 403  # CSRF first
    register_and_verify(client, outbox, "csrf@example.com")
    r = client.post(f"{API}/resumes", files={"file": ("a.txt", b"x", "text/plain")})
    assert r.status_code == 403


def test_rejects_spoofed_and_oversized(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "bad@example.com")
    r = _upload(client, t, b"MZ\x90\x00binary", "resume.pdf")
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported"
    r = _upload(client, t, fx.docx(["x"], macro=True), "resume.docx")
    assert r.status_code == 422 and r.json()["error"]["code"] == "macro"
    big = b"a" * (settings.max_resume_bytes + 10)
    assert _upload(client, t, big, "big.txt").status_code == 413
    assert client.get(f"{API}/resumes").json() == []
    assert not any((settings.storage_dir).rglob("*")) if settings.storage_dir.exists() else True


def test_full_resume_flow(client: TestClient, outbox: Outbox, settings: Settings) -> None:
    t = register_and_verify(client, outbox, "resume@example.com")
    r = _upload(
        client, t, fx.SAMPLE_RESUME.encode(), "../../etc/Asha Resume.txt", title="Analyst CV"
    )
    assert r.status_code == 202, r.text
    v = r.json()
    assert v["status"] == "uploaded" and v["filename"] == "Asha Resume.txt"
    # Stored privately under a generated key, not the user's name
    stored = [p for p in settings.storage_dir.rglob("*") if p.is_file()]
    assert len(stored) == 1 and "Asha" not in stored[0].name

    _drain()
    v = client.get(f"{API}/resumes/versions/{v['id']}").json()
    assert v["status"] == "review" and v["proposals_created"] > 5
    assert v["extractor"] == "rules-v1"

    # Nothing confirmed automatically
    prof = client.get(f"{API}/profile").json()
    assert sum(prof["counts"].values()) == 0 and prof["pending_review"] == v["proposals_created"]
    skills = client.get(f"{API}/profile/skills?state=proposed").json()
    assert all(s["evidence_level"] == "document" and s["source_ref"] == v["id"] for s in skills)

    # Accept one as-is, edit-accept another, reject one
    by_name = {s["name"].lower(): s for s in skills}
    assert (
        _req(
            client,
            t,
            "POST",
            f"/profile/skills/{by_name['python']['id']}/decision",
            {"decision": "confirm"},
        ).status_code
        == 200
    )
    assert (
        _req(
            client,
            t,
            "POST",
            f"/profile/skills/{by_name['sql']['id']}/decision",
            {"decision": "confirm", "edits": {"level": "intermediate"}},
        ).status_code
        == 200
    )
    assert (
        _req(
            client,
            t,
            "POST",
            f"/profile/skills/{by_name['git']['id']}/decision",
            {"decision": "reject"},
        ).status_code
        == 200
    )
    # A manual fact the resume never touched
    _req(client, t, "POST", "/profile/skills", {"name": "Tally"})

    # Owner can download their file; others can't
    dl = client.get(f"{API}/resumes/versions/{v['id']}/file")
    assert dl.status_code == 200 and dl.content == fx.SAMPLE_RESUME.encode()
    assert "attachment" in dl.headers["content-disposition"]

    resume_id = client.get(f"{API}/resumes").json()[0]["id"]
    client.cookies.clear()
    t2 = register_and_verify(client, outbox, "other@example.com")
    assert client.get(f"{API}/resumes/versions/{v['id']}/file").status_code == 404
    assert client.get(f"{API}/resumes/versions/{v['id']}").status_code == 404
    assert _req(client, t2, "DELETE", f"/resumes/{resume_id}").status_code == 404
    client.cookies.clear()
    r = _req(client, register_and_verify_login(client, outbox), "DELETE", f"/resumes/{resume_id}")
    assert r.status_code == 200, r.text
    result = r.json()
    names = {s["name"].lower() for s in client.get(f"{API}/profile/skills").json()}
    # Python (accepted as-is → document-only) removed; SQL (user-edited) and Tally kept
    assert "python" not in names and "sql" in names and "tally" in names
    assert result["facts_kept"] == 1
    assert client.get(f"{API}/profile/skills?state=proposed").json() == []
    assert not [p for p in settings.storage_dir.rglob("*") if p.is_file()]
    assert client.get(f"{API}/resumes").json() == []


def register_and_verify_login(client: TestClient, outbox: Outbox) -> str:
    from tests.auth_helpers import STRONG, post

    r = post(client, "/auth/login", {"email": "resume@example.com", "password": STRONG})
    assert r.status_code == 200, r.text
    return str(r.json()["csrf_token"])


def test_new_version_and_duplicate_suggestions(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "ver@example.com")
    v1 = _upload(client, t, b"SKILLS\nPython, SQL\n", "a.txt").json()
    _drain()
    for s in client.get(f"{API}/profile/skills?state=proposed").json():
        _req(client, t, "POST", f"/profile/skills/{s['id']}/decision", {"decision": "confirm"})
    rid = client.get(f"{API}/resumes").json()[0]["id"]
    v2 = _upload(client, t, b"SKILLS\nPython, SQL, Excel\n", "b.txt", resume_id=rid).json()
    assert v2["version"] == 2 and v1["version"] == 1
    _drain()
    pending = client.get(f"{API}/profile/skills?state=proposed").json()
    assert [p["name"] for p in pending] == ["Excel"]  # already-confirmed skills not re-suggested


def test_failed_extraction_is_explained_and_retryable(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "fail@example.com")
    v = _upload(client, t, fx.pdf([[]]), "scan.pdf").json()
    _drain()
    v = client.get(f"{API}/resumes/versions/{v['id']}").json()
    assert v["status"] == "failed" and v["error_code"] == "no_text"
    assert "Scanned" in v["error_message"]
    r = _req(client, t, "POST", f"/resumes/versions/{v['id']}/retry")
    assert r.status_code == 200 and r.json()["status"] == "uploaded"
