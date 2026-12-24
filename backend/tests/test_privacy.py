"""Data rights (CLAUDE.md §16, §21): export, account deletion, deletion ledger replay after a
restore, retention and housekeeping."""

from __future__ import annotations

import io
import json
import os
import uuid
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from app.core import jobs
from app.core.config import Settings
from app.core.storage import get_storage
from app.db.session import new_session
from app.domains.auth.models import User, UserSession
from app.domains.coaching.models import PracticeAttempt
from app.domains.privacy import ledger, service
from app.domains.privacy.models import DeletionLedger, ExportRequest, LedgerKind
from app.domains.resume import tasks as resume_tasks
from tests.auth_helpers import API, STRONG, register_and_verify
from tests.conftest import Outbox

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]

RESUME = b"Asha Rao\nSkills: Python, SQL\nExperience: Data intern at Example Co, 2025\n"


@pytest.fixture
def settings(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Settings]:
    s = settings.model_copy(update={"storage_dir": tmp_path / "storage"})
    from app.core import config

    # Workers and services read global settings; point them at the same private paths.
    monkeypatch.setattr(config, "get_settings", lambda: s)
    monkeypatch.setattr(service, "get_settings", lambda: s)
    monkeypatch.setattr(resume_tasks, "get_settings", lambda: s)
    yield s


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def _drain() -> None:
    with new_session() as db:
        jobs.drain(db)


def _uid(email: str) -> uuid.UUID:
    with new_session() as db:
        return db.scalars(select(User.id).where(User.email == email)).one()


def _attempt(client: TestClient, token: str) -> str:
    r = _req(
        client,
        token,
        "POST",
        "/coaching/attempts",
        {"mode": "hr", "prompt_id": "hr-en-1", "text": "I enjoy leading small teams."},
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _reauth(client: TestClient, token: str) -> None:
    r = _req(client, token, "POST", "/account/reauth", {"password": STRONG})
    assert r.status_code == 200, r.text


# ── export ───────────────────────────────────────────────────────────────────────────────


def test_export_contains_own_data_and_files_but_no_secrets(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "exp@example.com")
    r = _req(client, t, "POST", "/profile/skills", {"name": "SQL", "level": "intermediate"})
    assert r.status_code == 201, r.text
    r = client.post(
        f"{API}/resumes",
        files={"file": ("asha.txt", RESUME, "text/plain")},
        headers={"x-csrf-token": t},
    )
    assert r.status_code in (201, 202), r.text
    _attempt(client, t)
    _drain()

    # Export needs a fresh password confirmation.
    assert _req(client, t, "POST", "/account/exports").json()["error"]["code"] == "reauth_required"
    _reauth(client, t)
    r = _req(client, t, "POST", "/account/exports")
    assert r.status_code == 202 and r.json()["status"] == "pending"
    # Asking again while one is pending returns the same request.
    assert _req(client, t, "POST", "/account/exports").json()["id"] == r.json()["id"]
    _drain()

    data = client.get(f"{API}/account/data").json()
    ready = data["exports"][0]
    assert ready["status"] == "ready" and ready["expires_at"]
    z = client.get(f"{API}/account/exports/{ready['id']}/download")
    assert z.status_code == 200
    assert z.headers["content-type"] == "application/zip"
    assert "attachment" in z.headers["content-disposition"]

    zf = zipfile.ZipFile(io.BytesIO(z.content))
    names = set(zf.namelist())
    assert {"README.txt", "data_dictionary.json", "profile.json", "account.json"} <= names
    resume_files = [n for n in names if n.startswith("files/resumes/")]
    assert len(resume_files) == 1 and zf.read(resume_files[0]) == RESUME
    profile = json.loads(zf.read("profile.json"))
    # Confirmed and proposed (from the resume) skills are both exported, with their state.
    assert "SQL" in [s["name"] for s in profile["skills"]]
    assert json.loads(zf.read("practice.json"))["attempts"][0]["text"].startswith("I enjoy")
    account = json.loads(zf.read("account.json"))
    assert account["user"][0]["email"] == "exp@example.com"
    blob = b"".join(zf.read(n) for n in names if n.endswith(".json")).decode()
    for secret in ("password_hash", "token_hash", "csrf_hash", "storage_key", STRONG):
        assert secret not in blob
    dictionary = json.loads(zf.read("data_dictionary.json"))
    assert "skills" in dictionary["files"]["profile.json"]


def test_export_is_private_to_its_owner(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "own@example.com")
    _reauth(client, t)
    export_id = _req(client, t, "POST", "/account/exports").json()["id"]
    _drain()
    from app.main import create_app

    with TestClient(create_app(settings)) as other:
        t2 = register_and_verify(other, outbox, "other@example.com")
        _reauth(other, t2)
        r = other.get(f"{API}/account/exports/{export_id}/download")
        assert r.status_code == 404
        assert other.get(f"{API}/account/data").json()["exports"] == []


def test_exports_are_rate_limited(client: TestClient, outbox: Outbox, settings: Settings) -> None:
    t = register_and_verify(client, outbox, "rl@example.com")
    _reauth(client, t)
    for _ in range(3):
        assert _req(client, t, "POST", "/account/exports").status_code == 202
        _drain()
    r = _req(client, t, "POST", "/account/exports")
    assert r.status_code == 429


# ── account deletion ─────────────────────────────────────────────────────────────────────


def test_account_deletion_removes_data_files_and_session(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "bye@example.com")
    client.post(
        f"{API}/resumes",
        files={"file": ("cv.txt", RESUME, "text/plain")},
        headers={"x-csrf-token": t},
    )
    _attempt(client, t)
    _drain()
    uid = _uid("bye@example.com")
    root = settings.storage_dir
    assert any(p.is_file() for p in root.rglob("*"))

    from app.main import create_app

    with TestClient(create_app(settings)) as other:
        t2 = register_and_verify(other, outbox, "stay@example.com")
        _attempt(other, t2)

    bad = _req(client, t, "POST", "/account/delete", {"password": STRONG, "confirm": "yes"})
    assert bad.status_code == 422
    wrong = _req(client, t, "POST", "/account/delete", {"password": "nope", "confirm": "DELETE"})
    assert wrong.status_code == 401
    assert client.get(f"{API}/account/me").status_code == 200

    r = _req(client, t, "POST", "/account/delete", {"password": STRONG, "confirm": "DELETE"})
    assert r.status_code == 200, r.text
    assert r.json()["backups_clear_within_days"] == settings.backup_retention_days
    assert client.get(f"{API}/account/me").status_code == 401

    with new_session() as db:
        assert db.get(User, uid) is None
        assert db.scalars(select(PracticeAttempt).where(PracticeAttempt.user_id == uid)).all() == []
        assert (
            db.scalar(select(jobs.BackgroundJob).where(jobs.BackgroundJob.user_id == uid)) is None
        )
        row = db.scalars(select(DeletionLedger).where(DeletionLedger.owner_id == uid)).one()
        assert row.kind == "user" and row.filed_at is not None
        # The other account is untouched.
        assert db.scalar(select(User).where(User.email == "stay@example.com")) is not None
    assert not any(p.is_file() for p in (root / "resumes").rglob("*"))
    lines = ledger.read_file(settings.ledger_path)
    assert [(e["kind"], e["subject"]) for e in lines] == [("user", str(uid))]
    assert "bye@example.com" not in settings.ledger_path.read_text(encoding="utf-8")
    assert any("deleted" in m.subject for m in outbox.to("bye@example.com"))


# ── ledger replay after restore ──────────────────────────────────────────────────────────


def test_ledger_reapplies_deletions_after_an_older_backup_is_restored(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "restore@example.com")
    uid = _uid("restore@example.com")
    kept = _attempt(client, t)
    gone = _attempt(client, t)
    with new_session() as db:
        snapshot = db.get(PracticeAttempt, uuid.UUID(gone))
        assert snapshot is not None
        backup_row = {c.key: getattr(snapshot, c.key) for c in PracticeAttempt.__mapper__.columns}

    assert _req(client, t, "DELETE", f"/coaching/attempts/{gone}").status_code == 204

    # Simulate restoring a backup taken before the deletion: the row is back and the
    # database copy of the ledger does not know about the deletion yet.
    with new_session() as db:
        db.add(PracticeAttempt(**backup_row))
        db.execute(text("DELETE FROM deletion_ledger"))
        db.commit()
        result = ledger.apply(db, settings)
        assert result["merged"] == 1 and result["applied"] == 1 and result["failed"] == 0
        assert db.get(PracticeAttempt, uuid.UUID(gone)) is None
        assert db.get(PracticeAttempt, uuid.UUID(kept)) is not None
        # Replaying again is harmless.
        again = ledger.apply(db, settings)
        assert again["applied"] == 0 and again["gone"] == 1
        assert db.scalars(select(DeletionLedger.owner_id)).all() == [uid]


def test_ledger_reapplies_account_deletion_after_restore(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "acct@example.com")
    uid = _uid("acct@example.com")
    with new_session() as db:
        u = db.get(User, uid)
        assert u is not None
        backup_user = {c.key: getattr(u, c.key) for c in User.__mapper__.columns}
    _req(client, t, "POST", "/account/delete", {"password": STRONG, "confirm": "DELETE"})
    with new_session() as db:
        db.add(User(**backup_user))
        db.execute(text("DELETE FROM deletion_ledger"))
        db.commit()
        assert ledger.apply(db, settings)["applied"] == 1
        assert db.get(User, uid) is None


def test_ledger_file_ignores_a_torn_line(tmp_path: Path) -> None:
    p = tmp_path / "l.jsonl"
    good = {
        "id": str(uuid.uuid4()),
        "kind": "resume",
        "owner_id": str(uuid.uuid4()),
        "subject": str(uuid.uuid4()),
        "requested_at": "2026-12-01T00:00:00+00:00",
        "backups_clear_at": "2027-03-01T00:00:00+00:00",
    }
    p.write_text(json.dumps(good) + '\n{"id": "trunc', encoding="utf-8")
    assert [e["id"] for e in ledger.read_file(p)] == [good["id"]]


def test_ledger_prune_drops_entries_after_backups_expire(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "prune@example.com")
    a = _attempt(client, t)
    _req(client, t, "DELETE", f"/coaching/attempts/{a}")
    later = datetime.now(UTC) + timedelta(days=settings.backup_retention_days + 1)
    with new_session() as db:
        assert ledger.prune(db, settings, later) == 1
        assert db.scalars(select(DeletionLedger)).all() == []
    assert ledger.read_file(settings.ledger_path) == []


def test_user_sees_deletion_and_backup_status(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "status@example.com")
    a = _attempt(client, t)
    _req(client, t, "DELETE", f"/coaching/attempts/{a}")
    d = client.get(f"{API}/account/data").json()["deletions"]
    assert d["deleted_items"] == 1 and d["backup_copies_pending"] == 1 and d["backups_clear_by"]


def test_failed_deletion_leaves_no_ledger_entry(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "nf@example.com")
    r = _req(client, t, "DELETE", f"/coaching/attempts/{uuid.uuid4()}")
    assert r.status_code == 404
    with new_session() as db:
        assert db.scalars(select(DeletionLedger)).all() == []


# ── retention and housekeeping ───────────────────────────────────────────────────────────


def test_retention_auto_deletes_old_practice(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "ret@example.com")
    bad = _req(client, t, "PUT", "/account/retention", {"interviews_days": 7})
    assert bad.status_code == 422
    r = _req(client, t, "PUT", "/account/retention", {"interviews_days": 30, "practice_days": 30})
    assert r.json()["practice_days"] == 30
    old, new = _attempt(client, t), _attempt(client, t)
    with new_session() as db:
        db.execute(
            update(PracticeAttempt)
            .where(PracticeAttempt.id == uuid.UUID(old))
            .values(created_at=datetime.now(UTC) - timedelta(days=40))
        )
        db.commit()
        out = service.run_maintenance(db, settings)
        assert out["retention"]["practice"] == 1
        assert db.get(PracticeAttempt, uuid.UUID(old)) is None
        assert db.get(PracticeAttempt, uuid.UUID(new)) is not None
        row = db.scalars(select(DeletionLedger)).one()
        assert row.reason == "retention"


def test_inactive_account_gets_notice_then_deletion(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    register_and_verify(client, outbox, "idle@example.com")
    uid = _uid("idle@example.com")
    long_ago = datetime.now(UTC) - timedelta(days=24 * 31)
    with new_session() as db:
        db.execute(
            update(User).where(User.id == uid).values(created_at=long_ago, last_login_at=long_ago)
        )
        db.execute(
            update(UserSession).where(UserSession.user_id == uid).values(last_seen_at=long_ago)
        )
        db.commit()
        first = service.run_maintenance(db, settings)
        assert first["inactive_accounts"] == {"notified": 1, "deleted": 0}
        assert any("deleted if unused" in m.subject for m in outbox.to("idle@example.com"))
        # Not deleted until the notice period has passed.
        assert service.run_maintenance(db, settings)["inactive_accounts"]["deleted"] == 0
        db.execute(
            update(User)
            .where(User.id == uid)
            .values(inactivity_notice_at=datetime.now(UTC) - timedelta(days=31))
        )
        db.commit()
        assert service.run_maintenance(db, settings)["inactive_accounts"]["deleted"] == 1
        assert db.get(User, uid) is None


def test_signing_in_cancels_the_inactivity_notice(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    register_and_verify(client, outbox, "back@example.com")
    uid = _uid("back@example.com")
    with new_session() as db:
        db.execute(
            update(User).where(User.id == uid).values(inactivity_notice_at=datetime.now(UTC))
        )
        db.commit()
    r = client.post(
        f"{API}/auth/login",
        json={"email": "back@example.com", "password": STRONG},
        headers={"x-csrf-token": client.get(f"{API}/auth/csrf").json()["csrf_token"]},
    )
    assert r.status_code == 200, r.text
    with new_session() as db:
        u = db.get(User, uid)
        assert u is not None and u.inactivity_notice_at is None


def test_expired_exports_and_orphan_files_are_removed(
    client: TestClient, outbox: Outbox, settings: Settings
) -> None:
    t = register_and_verify(client, outbox, "exp2@example.com")
    _reauth(client, t)
    _req(client, t, "POST", "/account/exports")
    _drain()
    storage = get_storage(settings.storage_dir)
    orphan = storage.put("resumes", b"left behind")
    fresh = storage.put("documents", b"upload in progress")
    old = datetime.now(UTC) - timedelta(days=2)
    path = settings.storage_dir / orphan
    os.utime(path, (old.timestamp(), old.timestamp()))
    with new_session() as db:
        req = db.scalars(select(ExportRequest)).one()
        key = req.storage_key
        assert key and storage.exists(key)
        req.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
        out = service.run_maintenance(db, settings)
        assert out["exports_expired"] == 1 and out["orphan_files"] == 1
        assert not storage.exists(key) and not storage.exists(orphan)
        assert storage.exists(fresh)
        assert db.scalars(select(ExportRequest.status)).one() == "expired"


def test_daily_maintenance_is_enqueued_once_per_day(settings: Settings) -> None:
    with new_session() as db:
        service.schedule_daily(db)
        service.schedule_daily(db)
        kinds = db.scalars(
            select(jobs.BackgroundJob.kind).where(jobs.BackgroundJob.kind == "privacy.maintenance")
        ).all()
        assert len(kinds) == 1


def test_ledger_kinds_cover_every_user_delete_route() -> None:
    """Every user-facing DELETE route for personal content records a ledger entry."""
    import inspect

    from app.domains.coaching import router as coaching
    from app.domains.interview import router as interview
    from app.domains.learning import router as learning
    from app.domains.profile import router as profile
    from app.domains.resume import router as resume
    from app.domains.roadmap import router as roadmap
    from app.providers import byok  # the own-key DELETE route records its entry here

    src = "".join(
        inspect.getsource(m)
        for m in (coaching, interview, learning, profile, resume, roadmap, byok)
    )
    for kind in LedgerKind:
        if kind is LedgerKind.USER:
            continue
        assert f"LedgerKind.{kind.name}" in src, kind
