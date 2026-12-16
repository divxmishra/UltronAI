"""Backups (CLAUDE.md §18, §21): authenticated encryption, rotation, and a full backup → restore
into an isolated database with the deletion ledger re-applied."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from app.core import jobs
from app.core.config import Settings
from app.db.session import new_session
from app.domains.privacy import service as privacy_service
from app.domains.resume import tasks as resume_tasks
from app.ops import backup
from app.ops import crypto_stream as cs
from tests.auth_helpers import API, register_and_verify
from tests.conftest import Outbox

# ── encryption (unit) ────────────────────────────────────────────────────────────────────


@pytest.fixture
def small_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cs, "CHUNK", 1000)


def _roundtrip(tmp_path: Path, data: bytes, key: bytes) -> Path:
    src, enc = tmp_path / "p", tmp_path / "e"
    src.write_bytes(data)
    cs.encrypt_file(src, enc, key)
    return enc


@pytest.mark.usefixtures("small_chunks")
@pytest.mark.parametrize("size", [0, 1, 999, 1000, 1001, 5500])
def test_encryption_round_trip(tmp_path: Path, size: int) -> None:
    key = cs.parse_key(cs.new_key())
    data = os.urandom(size)
    enc = _roundtrip(tmp_path, data, key)
    if size >= 64:
        assert data[:64] not in enc.read_bytes()
    out = tmp_path / "d"
    cs.decrypt_file(enc, out, key)
    assert out.read_bytes() == data


@pytest.mark.usefixtures("small_chunks")
def test_wrong_key_tamper_truncation_and_appending_are_rejected(tmp_path: Path) -> None:
    key = cs.parse_key(cs.new_key())
    enc = _roundtrip(tmp_path, os.urandom(3500), key)
    blob = enc.read_bytes()
    out = tmp_path / "d"

    with pytest.raises(cs.BackupCryptoError, match="different key"):
        cs.decrypt_file(enc, out, cs.parse_key(cs.new_key()))

    flipped = bytearray(blob)
    flipped[cs.HEADER_LEN + 50] ^= 1
    enc.write_bytes(bytes(flipped))
    with pytest.raises(cs.BackupCryptoError, match="damaged"):
        cs.decrypt_file(enc, out, key)

    # Drop the final chunk: the last real chunk is not marked final, so this is detected.
    first_len = int.from_bytes(blob[cs.HEADER_LEN : cs.HEADER_LEN + 4], "big")
    cut = cs.HEADER_LEN + 4 + first_len
    enc.write_bytes(blob[:cut])
    with pytest.raises(cs.BackupCryptoError, match="truncated"):
        cs.decrypt_file(enc, out, key)

    enc.write_bytes(blob + b"extra")
    with pytest.raises(cs.BackupCryptoError, match="after the final chunk"):
        cs.decrypt_file(enc, out, key)

    enc.write_bytes(b"not a bundle")
    with pytest.raises(cs.BackupCryptoError, match="not an ULTRON"):
        cs.decrypt_file(enc, out, key)


def test_bad_keys_are_refused() -> None:
    with pytest.raises(cs.BackupCryptoError):
        cs.parse_key("short")
    with pytest.raises(backup.BackupError, match="ULTRON_BACKUP_KEY"):
        backup._key(Settings(backup_key=SecretStr("")))


def test_rotation_keeps_the_retention_window(tmp_path: Path) -> None:
    now = datetime(2026, 12, 17, tzinfo=UTC)
    for days in (1, 89, 91, 200):
        stamp = (now - timedelta(days=days)).strftime("%Y%m%dT%H%M%SZ")
        (tmp_path / f"ultron-backup-{stamp}.ubk").write_bytes(b"x")
        (tmp_path / f"ultron-backup-{stamp}.ubk.sha256").write_text("x")
    removed = backup.rotate(tmp_path, 90, now)
    assert len(removed) == 2
    assert len(list(tmp_path.glob("*.ubk"))) == 2
    assert len(list(tmp_path.glob("*.sha256"))) == 2


# ── full backup → restore (integration) ──────────────────────────────────────────────────


def _pg_tools_available() -> str | None:
    """Why the integration test cannot run here, or None if it can."""
    if os.environ.get("ULTRON_BACKUP_PG_CONTAINER"):
        return None
    tool = shutil.which("pg_dump")
    if tool is None:
        return "pg_dump not installed and ULTRON_BACKUP_PG_CONTAINER not set"
    out = subprocess.run([tool, "--version"], capture_output=True, text=True, check=False)  # noqa: S603
    major = re.search(r"(\d+)\.", out.stdout)
    if not major or int(major.group(1)) < 17:
        return "pg_dump older than the PostgreSQL 17 server"
    return None


@pytest.fixture
def backup_settings(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Settings]:
    reason = _pg_tools_available()
    if reason:
        pytest.skip(f"BLOCKED: {reason}")
    s = settings.model_copy(
        update={
            "storage_dir": tmp_path / "storage",
            "backup_key": SecretStr(cs.new_key()),
            "backup_dir": tmp_path / "backups",
            "backup_pg_container": os.environ.get("ULTRON_BACKUP_PG_CONTAINER", ""),
        }
    )
    from app.core import config

    monkeypatch.setattr(config, "get_settings", lambda: s)
    monkeypatch.setattr(privacy_service, "get_settings", lambda: s)
    monkeypatch.setattr(resume_tasks, "get_settings", lambda: s)
    yield s


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_backup_restore_reapplies_later_deletions(
    backup_settings: Settings, outbox: Outbox, scratch_db_url: str, tmp_path: Path
) -> None:
    s = backup_settings
    from app.main import create_app

    with TestClient(create_app(s)) as client:
        t = register_and_verify(client, outbox, "bk@example.com")
        h = {"x-csrf-token": t}
        r = client.post(
            f"{API}/resumes", files={"file": ("cv.txt", b"Skills: SQL\n", "text/plain")}, headers=h
        )
        assert r.status_code in (201, 202), r.text
        with new_session() as db:
            jobs.drain(db)
        ids = [
            client.post(
                f"{API}/coaching/attempts",
                json={"mode": "hr", "prompt_id": "hr-en-1", "text": f"Answer {i}"},
                headers=h,
            ).json()["id"]
            for i in range(2)
        ]

        made = backup.create(s)
        assert backup.verify(s, Path(made["bundle"]))["ok"]

        # A deletion after the backup was taken.
        assert client.delete(f"{API}/coaching/attempts/{ids[0]}", headers=h).status_code == 204

    target = tmp_path / "restored" / "storage"
    report = backup.restore(
        s, Path(made["bundle"]), scratch_db_url, target, extra_ledgers=[s.ledger_path]
    )
    assert report["ok"], report
    assert report["steps"]["ledger"]["applied"] >= 1
    assert report["steps"]["file_references"] == {"checked": 1, "missing": 0}
    engine = create_engine(scratch_db_url)
    try:
        with engine.connect() as c:
            left = c.execute(text("SELECT id FROM practice_attempts")).scalars().all()
            emails = c.execute(text("SELECT email FROM users")).scalars().all()
    finally:
        engine.dispose()
    assert [str(x) for x in left] == [ids[1]]
    assert emails == ["bk@example.com"]

    # Restoring again into the same (now non-empty) database is refused.
    with pytest.raises(backup.BackupError, match="not empty"):
        backup.restore(s, Path(made["bundle"]), scratch_db_url, tmp_path / "other")


@pytest.mark.integration
@pytest.mark.usefixtures("clean_db")
def test_tampered_bundle_is_refused_before_restore(
    backup_settings: Settings, scratch_db_url: str, tmp_path: Path
) -> None:
    made = backup.create(backup_settings)
    bundle = Path(made["bundle"])
    data = bytearray(bundle.read_bytes())
    data[-5] ^= 1
    bundle.write_bytes(bytes(data))
    with pytest.raises(backup.BackupError, match="checksum"):
        backup.verify(backup_settings, bundle)
    with pytest.raises(backup.BackupError, match="checksum"):
        backup.restore(backup_settings, bundle, scratch_db_url, tmp_path / uuid.uuid4().hex)
