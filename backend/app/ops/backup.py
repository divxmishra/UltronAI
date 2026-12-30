"""Encrypted backups and restore drills (CLAUDE.md §18, docs/BACKUP_RESTORE.md).

Run from ./backend:

    python -m app.ops.backup keygen                 # print a new ULTRON_BACKUP_KEY
    python -m app.ops.backup create [--out DIR]     # one encrypted bundle (.ubk + .sha256)
    python -m app.ops.backup verify BUNDLE          # checksum, decrypt, every hash in the manifest
    python -m app.ops.backup restore BUNDLE --database-url URL --storage-dir DIR [--ledger FILE…]
    python -m app.ops.backup drill                  # create → verify → restore into a scratch DB

A bundle holds: ``manifest.json`` (format, time, migration revision, sizes and SHA-256 of every
part, row counts), ``db.dump`` (``pg_dump -Fc``), the deletion-ledger file and every stored file.
It is encrypted (see ``crypto_stream``) before it is written; plaintext only ever exists in a
temporary folder that is removed afterwards.

Consistency: the database is dumped first, then files are copied. Stored files are
write-once (new key per upload), so every file the dump references is still present unless it
was deleted in between, and such deletions are in the ledger, which the restore re-applies.

Restore never overwrites: the target database must be empty and the target storage folder empty
or missing. Every step that writes runs in a child process whose environment points only at
the target, so the live database and files cannot be touched by mistake.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

from app.core.config import REPO_ROOT, Settings, get_settings
from app.ops import crypto_stream as cs

FORMAT = "ultron-backup-v1"
BACKEND = Path(__file__).resolve().parents[2]
DRILL_DB = "ultron_restore_drill"
STORAGE_NAMESPACES = ("resumes", "documents", "exports")


class BackupError(Exception):
    pass


# ── helpers ──────────────────────────────────────────────────────────────────────────────


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _key(settings: Settings) -> bytes:
    raw = settings.backup_key.get_secret_value()
    if not raw:
        raise BackupError(
            "ULTRON_BACKUP_KEY is not set. Generate one with `python -m app.ops.backup keygen`, "
            "put it in .env, and keep a copy somewhere other than this machine."
        )
    return cs.parse_key(raw)


def _url(settings: Settings) -> URL:
    return make_url(settings.database_url.get_secret_value())


def _plain_url(url: URL) -> str:
    return url.render_as_string(hide_password=False)


_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _pg(
    settings: Settings, url: URL, tool: str, args: list[str]
) -> tuple[list[str], dict[str, str]]:
    """Command and environment for a PostgreSQL client tool, on the host or in a container.
    The password travels in PGPASSWORD (never on a command line)."""
    env = {**os.environ, "PGPASSWORD": url.password or ""}
    passed = ["-e", "PGPASSWORD"]
    sslmode = url.query.get("sslmode")
    if isinstance(sslmode, str) and sslmode:
        env["PGSSLMODE"] = sslmode  # hosted databases (e.g. Neon) require TLS
        passed += ["-e", "PGSSLMODE"]
    if settings.backup_pg_container:
        cmd = ["docker", "exec", "-i", *passed, settings.backup_pg_container, tool]
        if (url.host or "localhost") in _LOCAL_HOSTS:
            # A database published on this machine is the container's own server.
            cmd += ["-h", "localhost", "-p", "5432"]
        else:
            # A remote database: the container only lends its client tools.
            cmd += ["-h", str(url.host), "-p", str(url.port or 5432)]
    else:
        if shutil.which(tool) is None:
            raise BackupError(
                f"{tool} not found. Install the PostgreSQL client tools or set "
                "ULTRON_BACKUP_PG_CONTAINER to the database container's name."
            )
        cmd = [tool, "-h", url.host or "localhost", "-p", str(url.port or 5432)]
    cmd += ["-U", url.username or "postgres", "-d", url.database or "", *args]
    return cmd, env


def _run(cmd: list[str], env: dict[str, str], **kw: Any) -> subprocess.CompletedProcess[bytes]:
    proc = subprocess.run(cmd, env=env, capture_output="stdout" not in kw, check=False, **kw)  # noqa: S603
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode(errors="replace").strip().splitlines()
        raise BackupError(f"{Path(cmd[0]).name} failed: {err[-1] if err else proc.returncode}")
    return proc


def _child(env_overrides: dict[str, str], args: list[str]) -> subprocess.CompletedProcess[bytes]:
    """Run ``python <args>`` from ./backend with settings pointed at the restore target."""
    env = {**os.environ, **env_overrides}
    proc = subprocess.run(  # noqa: S603 — fixed interpreter and module, no shell
        [sys.executable, *args], cwd=BACKEND, env=env, capture_output=True, check=False
    )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or b"").decode(errors="replace").strip().splitlines()
        raise BackupError(f"{' '.join(args[:3])} failed: {tail[-1] if tail else proc.returncode}")
    return proc


def _storage_files(root: Path) -> Iterator[tuple[str, Path]]:
    for ns in STORAGE_NAMESPACES:
        base = root / ns
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*/*")):
            if path.is_file() and not path.suffix:
                yield f"{ns}/{path.parent.name}/{path.name}", path


def _head_revision() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini"))).get_current_head()
    return head or ""


def _db_facts(url: str) -> dict[str, Any]:
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            rev = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
            tables = c.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY 1"
                )
            ).scalars()
            counts = {
                t: c.execute(text(f'SELECT count(*) FROM "{t}"')).scalar()  # noqa: S608 — names from the catalog
                for t in tables
            }
    finally:
        engine.dispose()
    return {"alembic_revision": rev, "row_counts": counts}


# ── create ───────────────────────────────────────────────────────────────────────────────


def create(settings: Settings, out_dir: Path | None = None) -> dict[str, Any]:
    key = _key(settings)
    out = (out_dir or settings.backup_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    url = _url(settings)

    # Make sure every committed deletion is in the ledger file that goes into the bundle.
    from app.db import models as _models  # noqa: F401
    from app.db.session import new_session
    from app.domains.privacy import ledger

    with new_session() as db:
        ledger.file_pending(db, settings)

    started = datetime.now(UTC)
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    name = f"ultron-backup-{stamp}.ubk"
    with tempfile.TemporaryDirectory(dir=out, prefix=".tmp-") as tmp_s:
        tmp = Path(tmp_s)
        dump = tmp / "db.dump"
        cmd, env = _pg(settings, url, "pg_dump", ["-Fc", "--no-owner", "--no-privileges"])
        with open(dump, "wb") as fh:
            _run(cmd, env, stdout=fh, stderr=subprocess.PIPE)
        facts = _db_facts(_plain_url(url))

        files: list[dict[str, Any]] = []
        # With the database storage backend the file bytes are rows in db.dump already.
        local = settings.storage_backend == "local"
        for key_name, path in _storage_files(settings.storage_dir.resolve()) if local else ():
            files.append({"key": key_name, "sha256": _sha256(path), "bytes": path.stat().st_size})
        ledger_src = settings.ledger_path
        ledger_entry = None
        if ledger_src.exists():
            shutil.copy2(ledger_src, tmp / "deletion-ledger.jsonl")
            ledger_entry = {
                "file": "deletion-ledger.jsonl",
                "sha256": _sha256(tmp / "deletion-ledger.jsonl"),
            }
        manifest = {
            "format": FORMAT,
            "created_at": started.isoformat(),
            "alembic_revision": facts["alembic_revision"],
            "database": {"file": "db.dump", "sha256": _sha256(dump), "bytes": dump.stat().st_size},
            "ledger": ledger_entry,
            "files": files,
            "storage_backend": settings.storage_backend,
            "row_counts": facts["row_counts"],
        }
        (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        plain = tmp / "bundle.tar.gz"
        with tarfile.open(plain, "w:gz") as tf:
            tf.add(tmp / "manifest.json", "manifest.json")
            tf.add(dump, "db.dump")
            if ledger_entry:
                tf.add(tmp / "deletion-ledger.jsonl", "deletion-ledger.jsonl")
            root = settings.storage_dir.resolve()
            for f in files:
                tf.add(root / f["key"], f"files/{f['key']}")
        target = out / name
        cs.encrypt_file(plain, target, key)
    digest = _sha256(target)
    (out / f"{name}.sha256").write_text(f"{digest}  {name}\n", encoding="utf-8")
    pruned = rotate(out, settings.backup_retention_days)
    return {
        "bundle": str(target),
        "sha256": digest,
        "bytes": target.stat().st_size,
        "created_at": manifest["created_at"],
        "alembic_revision": manifest["alembic_revision"],
        "files": len(files),
        "seconds": round((datetime.now(UTC) - started).total_seconds(), 2),
        "rotated_out": pruned,
    }


def rotate(out: Path, days: int, now: datetime | None = None) -> list[str]:
    """Delete bundles older than the retention window (by the time in their name)."""
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    removed = []
    for b in out.glob("ultron-backup-*.ubk"):
        try:
            when = datetime.strptime(b.stem.removeprefix("ultron-backup-"), "%Y%m%dT%H%M%SZ")
        except ValueError:
            continue
        if when.replace(tzinfo=UTC) < cutoff:
            b.unlink(missing_ok=True)
            (out / f"{b.name}.sha256").unlink(missing_ok=True)
            removed.append(b.name)
    return removed


# ── verify ───────────────────────────────────────────────────────────────────────────────


def _open(bundle: Path, key: bytes, into: Path) -> dict[str, Any]:
    """Check the checksum file, decrypt, extract safely and verify every hash."""
    side = bundle.with_name(f"{bundle.name}.sha256")
    if side.exists():
        expected = side.read_text(encoding="utf-8").split()[0]
        if _sha256(bundle) != expected:
            raise BackupError("checksum mismatch: the bundle file was changed or damaged")
    plain = into / "bundle.tar.gz"
    cs.decrypt_file(bundle, plain, key)
    with tarfile.open(plain, "r:gz") as tf:
        tf.extractall(into / "x", filter="data")  # rejects absolute paths, links, traversal
    plain.unlink()
    x = into / "x"
    manifest: dict[str, Any] = json.loads((x / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != FORMAT:
        raise BackupError(f"unsupported bundle format {manifest.get('format')!r}")
    if _sha256(x / "db.dump") != manifest["database"]["sha256"]:
        raise BackupError("database dump hash mismatch")
    if manifest["ledger"] and _sha256(x / "deletion-ledger.jsonl") != manifest["ledger"]["sha256"]:
        raise BackupError("ledger hash mismatch")
    for f in manifest["files"]:
        p = x / "files" / f["key"]
        if not p.is_file() or _sha256(p) != f["sha256"]:
            raise BackupError(f"stored file hash mismatch: {f['key']}")
    return manifest


def verify(settings: Settings, bundle: Path) -> dict[str, Any]:
    key = _key(settings)
    with tempfile.TemporaryDirectory(prefix="ultron-verify-") as tmp:
        m = _open(bundle, key, Path(tmp))
    return {
        "bundle": str(bundle),
        "ok": True,
        "created_at": m["created_at"],
        "alembic_revision": m["alembic_revision"],
        "database_bytes": m["database"]["bytes"],
        "files": len(m["files"]),
        "ledger": bool(m["ledger"]),
    }


# ── restore ──────────────────────────────────────────────────────────────────────────────


def _empty_database(url: str) -> None:
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            n = c.execute(
                text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
            ).scalar()
    finally:
        engine.dispose()
    if n:
        raise BackupError("the target database is not empty; restore never overwrites data")


def restore(
    settings: Settings,
    bundle: Path,
    target_url: str,
    target_storage: Path,
    extra_ledgers: list[Path] | None = None,
) -> dict[str, Any]:
    key = _key(settings)
    t0 = time.monotonic()
    target_storage = target_storage.resolve()
    if target_storage.exists() and any(target_storage.iterdir()):
        raise BackupError("the target storage folder is not empty; restore never overwrites")
    _empty_database(target_url)
    tu = make_url(target_url)
    steps: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="ultron-restore-") as tmp_s:
        tmp = Path(tmp_s)
        manifest = _open(bundle, key, tmp)
        x = tmp / "x"
        steps["verified_seconds"] = round(time.monotonic() - t0, 2)

        cmd, env = _pg(
            settings, tu, "pg_restore", ["--no-owner", "--no-privileges", "--exit-on-error"]
        )
        with open(x / "db.dump", "rb") as fh:
            _run(cmd, env, stdin=fh)
        steps["database_restored"] = True

        child_env = {
            "ULTRON_DATABASE_URL": target_url,
            "ULTRON_STORAGE_DIR": str(target_storage),
            "ULTRON_LEDGER_PATH": str(target_storage.parent / "ledger" / "deletion-ledger.jsonl"),
            "ULTRON_PROVIDER_KILL_SWITCH": "",
        }
        _child(child_env, ["-m", "alembic", "upgrade", "head"])
        steps["migrated_to"] = _head_revision()

        target_storage.mkdir(parents=True, exist_ok=True)
        for f in manifest["files"]:
            dst = target_storage / f["key"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(x / "files" / f["key"], dst)
        steps["files_restored"] = len(manifest["files"])

        ledger_args = ["-m", "app.domains.privacy.cli", "apply-ledger"]
        if manifest["ledger"]:
            ledger_args.append(str(x / "deletion-ledger.jsonl"))
        ledger_args += [str(p) for p in extra_ledgers or []]
        out = _child(child_env, ledger_args)
        steps["ledger"] = json.loads(out.stdout.decode())

    # Verification on the restored copy (read-only queries).
    engine = create_engine(target_url)
    try:
        with engine.connect() as c:
            keys = [
                k
                for q in (
                    "SELECT storage_key FROM resume_versions WHERE storage_key IS NOT NULL",
                    "SELECT storage_key FROM learning_documents WHERE storage_key IS NOT NULL",
                    "SELECT storage_key FROM export_requests WHERE storage_key IS NOT NULL",
                )
                for k in c.execute(text(q)).scalars()
            ]
            in_db = set(c.execute(text("SELECT key FROM stored_files")).scalars())
    finally:
        engine.dispose()
    missing = [k for k in keys if k not in in_db and not (target_storage / k).is_file()]
    steps["file_references"] = {"checked": len(keys), "missing": len(missing)}
    audit = _child(
        {"ULTRON_DATABASE_URL": target_url}, ["-m", "app.domains.admin.cli", "verify-audit"]
    )
    steps["audit_chain"] = json.loads(audit.stdout.decode())
    facts = _db_facts(target_url)
    steps["schema_at_head"] = facts["alembic_revision"] == _head_revision()
    restored_at = datetime.now(UTC)
    created = datetime.fromisoformat(manifest["created_at"])
    ok = (
        steps["schema_at_head"]
        and not missing
        and steps["ledger"].get("failed", 0) == 0
        and steps["audit_chain"].get("ok", False)
    )
    return {
        "ok": ok,
        "bundle": str(bundle),
        "backup_created_at": manifest["created_at"],
        "restored_at": restored_at.isoformat(),
        "recovery_seconds": round(time.monotonic() - t0, 2),
        "data_loss_window_seconds": round((restored_at - created).total_seconds(), 2),
        "row_counts_backup": manifest["row_counts"],
        "row_counts_restored": facts["row_counts"],
        "steps": steps,
    }


# ── drill ────────────────────────────────────────────────────────────────────────────────


def _recreate_drill_db(settings: Settings) -> str:
    src = _url(settings)
    admin = src.set(database="postgres")
    engine = create_engine(_plain_url(admin), isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as c:
            c.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :d AND pid <> pg_backend_pid()"
                ),
                {"d": DRILL_DB},
            )
            c.execute(text(f'DROP DATABASE IF EXISTS "{DRILL_DB}"'))
            c.execute(text(f'CREATE DATABASE "{DRILL_DB}"'))
    finally:
        engine.dispose()
    return _plain_url(src.set(database=DRILL_DB))


def drill(settings: Settings) -> dict[str, Any]:
    """Create a bundle, verify it, restore it into a scratch database and folder, report."""
    work = REPO_ROOT / "var" / "restore-drill"
    if work.exists():
        shutil.rmtree(work)
    created = create(settings, settings.backup_dir / "drill")
    verified = verify(settings, Path(created["bundle"]))
    target = _recreate_drill_db(settings)
    report = restore(settings, Path(created["bundle"]), target, work / "storage")
    report["create"] = created
    report["verify"] = verified
    reports = REPO_ROOT / "var" / "drills"
    reports.mkdir(parents=True, exist_ok=True)
    path = reports / f"drill-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    report["report_file"] = str(path)
    return report


# ── CLI ──────────────────────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.ops.backup")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen")
    c = sub.add_parser("create")
    c.add_argument("--out", type=Path)
    v = sub.add_parser("verify")
    v.add_argument("bundle", type=Path)
    r = sub.add_parser("restore")
    r.add_argument("bundle", type=Path)
    r.add_argument("--database-url", required=True)
    r.add_argument("--storage-dir", type=Path, required=True)
    r.add_argument("--ledger", type=Path, nargs="*", default=[])
    sub.add_parser("drill")
    args = p.parse_args(argv)
    if args.cmd == "keygen":
        print(cs.new_key())
        print(
            "Put this in .env as ULTRON_BACKUP_KEY and store a second copy away from this machine "
            "(for example in a password manager). Without it no backup can be restored.",
            file=sys.stderr,
        )
        return 0
    settings = get_settings()
    try:
        if args.cmd == "create":
            out: dict[str, Any] = create(settings, args.out)
        elif args.cmd == "verify":
            out = verify(settings, args.bundle)
        elif args.cmd == "restore":
            out = restore(settings, args.bundle, args.database_url, args.storage_dir, args.ledger)
        else:
            out = drill(settings)
    except (BackupError, cs.BackupCryptoError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2, default=str))
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
