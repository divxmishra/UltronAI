# Backup and restore

**Status:** the tooling is built and tested locally and in CI (`backend/app/ops/backup.py`,
decision 0014). **Not live:** there is no production host and no off-site destination yet. An
independent destination must be chosen with you (CLAUDE.md §25 item 3) before any backup is
called "off-site". No backup is claimed to work until a restore drill passes on the real host.

## What a backup is

One encrypted file per run, `ultron-backup-<UTC time>.ubk`, plus `<name>.sha256` (checksum of the
encrypted file, so integrity can be checked without the key).

Inside (after decryption):

| Part | Content |
|---|---|
| `manifest.json` | format, creation time, migration revision, SHA-256 and size of every part, row counts per table (no content) |
| `db.dump` | `pg_dump -Fc --no-owner --no-privileges` of the whole database |
| `deletion-ledger.jsonl` | copy of the deletion ledger file (identifiers only) |
| `files/…` | every stored resume, learning document and export, under its storage key |

**Encryption:** AES-256-GCM in 4 MiB chunks (STREAM construction). Reordering, truncation,
appending, header swaps and wrong keys are all detected. Plaintext exists only in a temporary
folder that is deleted at the end of the run.

**Consistency:** the database is dumped first, then files are copied. Stored files are
write-once (each upload gets a new key), so every file the dump references is present unless it
was deleted in between; such deletions are in the ledger, which the restore re-applies. The
restore reports any reference without a file.

**Rotation:** bundles older than `ULTRON_BACKUP_RETENTION_DAYS` (90) are deleted by the next
`create`.

## Setup (done with you before deployment)

1. Generate a key: `python -m app.ops.backup keygen` (run from `backend`).
2. Put it in `.env` as `ULTRON_BACKUP_KEY=…`.
3. **Store a second copy of the key away from the server** (for example in your password
   manager). A restore on a new machine needs only the bundle and this key; without the key no
   backup can be restored.
4. If the PostgreSQL client tools are not on the host, set `ULTRON_BACKUP_PG_CONTAINER` to the
   database container's name (they run inside it; the password is passed by environment, never
   on a command line).
5. Off-site destination: **not chosen.** It must be free, independent of the hosting account,
   and allow automated uploads under its terms (to research and decide together).

## Commands (run from `backend`)

```
python -m app.ops.backup create [--out DIR]
python -m app.ops.backup verify BUNDLE
python -m app.ops.backup restore BUNDLE --database-url URL --storage-dir DIR [--ledger FILE …]
python -m app.ops.backup drill
```

`restore` refuses to run unless the target database has no tables and the target storage folder
is empty or missing; it never overwrites. Every step that writes (migrations, ledger replay)
runs in a child process whose settings point only at the target.

## Restore procedure (real incident)

1. Provision a clean host and database (any PostgreSQL 17 with pgvector).
2. Copy the newest bundle and its `.sha256` file, and get the backup key from its second copy.
3. Collect the newest ledger file you can find: the live `var/ledger/deletion-ledger.jsonl` if
   the old disk survived, otherwise the one inside the newest bundle (used automatically).
4. Run `restore` with `--ledger` pointing at any newer ledger copies.
5. Check the report: `ok: true`, `schema_at_head: true`, `file_references.missing: 0`,
   `ledger.failed: 0`, `audit_chain.ok: true`.
6. Only then point the application at the restored database and storage.

## Restore drill

`drill` creates a bundle, verifies it, restores it into the scratch database
`ultron_restore_drill` and the folder `var/restore-drill/`, and writes a report to `var/drills/`.

The steps (CLAUDE.md §18): consistent backup → integrity check → isolated restore → schema at
migration head → file references → deletion ledger applied → smoke checks (audit chain, row
counts) → timings recorded.

### Results

| Date | Where | Data | Result | Restore time | Notes |
|---|---|---|---|---|---|
| 2026-12-17 | Windows 11 laptop, Docker PostgreSQL 17 (tools in container) | e2e test database: 7 users, 36 stored files, 35 KB bundle | **ok** | 31.4 s (create 8.2 s, verify 1.5 s) | migrated to 0012; 1 file reference, 0 missing; 3 ledger entries, 0 failed; audit chain ok |
| 2026-12-24 | Production compose stack rehearsed on the laptop (`backup` service, `pg_dump` 17.12 in the image, data volume mounted) | Rehearsal data: 1 user, 1 indexed document, 34 KB bundle | **ok** | 67.7 s | migrated to 0014; 0 missing files; audit chain ok; schema at head |

The drill's "data loss window" (46 s) is only the gap between creating and restoring the test
bundle. The real recovery point is the time since the last scheduled backup, which is not set
up yet (it depends on the host).

Automated coverage (`backend/tests/test_backup.py`): encryption round trip and tamper cases,
rotation, a full backup → later deletion → restore into a scratch database where the deleted
item stays deleted and the stored file is present, refusal to restore over a non-empty database,
and refusal of a bundle whose checksum does not match.

## Not done yet

- Scheduled backups (a timer on the host) and upload to an independent destination.
- A drill on the real production host (the production layout itself was rehearsed locally on
  2026-12-24), then repeated for every release candidate.

## Local development data
The local DB lives in the Docker volume `ultron-dev_ultron_pgdata`. It contains only test data and
is not backed up. `docker compose -f compose.dev.yml down -v` destroys it.
