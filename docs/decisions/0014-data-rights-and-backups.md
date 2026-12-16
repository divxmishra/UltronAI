# 0014: Data rights, retention, deletion ledger and backups

- **Date:** 2026-12-17
- **Status:** Accepted for development. Backups are not live (no host, no off-site destination).
- **Relates to:** CLAUDE.md §16 (export, deletion, retention, ledger), §18 (backups, restore
  drill), §21 (regression scenarios "backup restore works", "ledger applied after restore").

## Decision

- **Export** is a background job producing one ZIP: JSON per area, original files, a data
  dictionary and a README. Secrets, internal security data, derived embeddings and other
  users' data are excluded by rule (column-name filter plus explicit allow-lists). It needs a
  recent password check, is limited to 3 a day and expires after 72 hours.
- **Account deletion** is immediate in the primary system: one `DELETE FROM users` relying on
  `ON DELETE CASCADE`, plus explicit removal of queued jobs and unlinking of provider usage.
  Files are deleted after the commit; an orphan sweep catches anything missed. It needs the
  password and the typed word DELETE.
- **Deletion ledger** stores identifiers only (kind, owner id, subject id, times). It is written
  in the same transaction as the deletion and then appended to a JSON-lines file outside the
  database. After a restore, the file (live copy or the one inside the newest bundle) is merged
  and every entry is replayed through the same service functions users trigger. Entries are
  pruned once every backup that could hold the data has expired.
- **Retention** runs as a daily queued job: optional per-user auto-delete for finished
  interviews and practice; inactive accounts get an email notice 30 days before deletion
  (cancelled by signing in, never applied to admins); logs, tokens, exports and expired
  sessions are pruned.
- **Backups** are encrypted bundles (AES-256-GCM, chunked) of a `pg_dump`, the stored files
  and the ledger file, with a manifest of hashes. The key is generated locally by the operator
  and must be kept off the server as well. Restores never overwrite and run their writing steps
  in child processes pointed only at the target.

## Alternatives considered

- *Soft delete with a purge later:* rejected; CLAUDE.md says soft deletion is not a substitute
  for deletion.
- *Ledger only in the database:* rejected; restoring an older backup would also restore an older
  ledger that does not know about later deletions.
- *Unencrypted dumps plus an encrypted upload tool:* rejected; plaintext would sit on disk and
  the protection would depend on the destination.
- *GPG or age for encryption:* would add an external binary on Windows and Linux; `cryptography`
  (Apache-2.0/BSD, already a common dependency) gives authenticated encryption in-process.

## Dependencies

- `cryptography==51.0.1` (free, open source).
- PostgreSQL 17 client tools for `pg_dump`/`pg_restore`, on the host or inside the database
  container (`ULTRON_BACKUP_PG_CONTAINER`). CI installs `postgresql-client-17` from the
  PostgreSQL project's apt repository.

## Known limitations

- No off-site destination yet; choosing one is a decision with the developer (§25 item 3).
- No scheduler on a host yet; the recovery point therefore depends on how backups are scheduled.
- Legal review of the retention periods is still required before launch (§25 item 12).

## Revisit

When the host and the backup destination are chosen, or if the export grows large enough to
need streaming instead of an in-memory ZIP.
