# Backup and restore

**Status: not implemented. Planned for Phase 5.** No backup is claimed to work until a restore
drill passes (CLAUDE.md §18).

## Requirements
Backups must be:
- coordinated across the database and files, with a manifest,
- encrypted before upload,
- stored off the instance, in a destination independent of the hosting account,
- integrity-checked,
- retained for 90 days.

A restore must work without access to the original VM or account, and the deletion ledger must be
re-applied after it.

## Restore drill (every release candidate)
1. Take a consistent DB and file backup.
2. Verify its integrity.
3. Restore into an isolated environment.
4. Verify the schema and migration head.
5. Verify file references and document retrieval.
6. Apply the deletion ledger.
7. Run the application and security smoke tests.
8. Record the actual RTO and RPO here.

## Local development data
The local DB lives in the Docker volume `ultron-dev_ultron_pgdata`. It contains only test data and
is not backed up. `docker compose -f compose.dev.yml down -v` destroys it.
