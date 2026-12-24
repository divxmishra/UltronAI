# Operations (local development)

There is no production environment. Public deployment is blocked until the Phase 6 release gate.

## Daily use

```powershell
docker compose -f compose.dev.yml up -d db                                # start DB (~50 MB RAM)
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload   # start app
cd backend; ..\.venv\Scripts\python -m app.worker; cd ..                # background worker (resume extraction)
docker compose -f compose.dev.yml down                                    # stop DB, keep data
```

- Readiness: `GET http://127.0.0.1:8000/api/v1/health/ready`
- Without the worker, uploads stay "Queued". It processes one job at a time (Ctrl+C stops it).
- Uploaded files live in `var/storage/` (git-ignored, private). Delete the folder to reset.
- Logs: JSON lines on stdout, each with `request_id`. No request or response bodies are logged.

## Memory on an 8 GB laptop
- Only the DB container is needed. Mailpit (`--profile mail`) is optional.
- Stop unrelated containers when working on ULTRON (`docker ps`, then `docker stop <name>`).
- Optional: cap the Docker/WSL VM in `%USERPROFILE%\.wslconfig`. This is a machine-wide setting,
  so change it only if you want to:
  ```ini
  [wsl2]
  memory=3GB
  ```
  Then run `wsl --shutdown` and restart Docker Desktop.

## Dependencies
- `requirements.txt` (runtime) and `requirements-dev.txt` (tests and tools) pin exact versions,
  including transitive ones.
- To upgrade:
  1. Run `pip install -U <pkg>` in the venv.
  2. Run all checks.
  3. Regenerate the pins with `pip freeze`, keeping runtime and dev separate.
  4. Run `pip-audit -r requirements.txt`.

## Configuration
All settings are environment variables with the `ULTRON_` prefix. See `.env.example`.
- Never commit `.env`.
- Never paste secrets into chat, issues or logs.
- Kill-switch a provider with `ULTRON_PROVIDER_KILL_SWITCH=<id>[,<id>]` and restart, or
  live from Admin console → AI providers (no restart).

## Admin access
There is no web sign-up for administrators. Register and verify a normal account first, then
grant permissions locally (decision 0013):

```powershell
cd backend
..\.venv\Scripts\python -m app.domains.admin.cli grant --email you@example.com --perm all
..\.venv\Scripts\python -m app.domains.admin.cli list
..\.venv\Scripts\python -m app.domains.admin.cli verify-audit
..\.venv\Scripts\python -m app.domains.admin.cli revoke --email you@example.com
..\.venv\Scripts\python -m app.domains.admin.cli revoke-sessions --email someone@example.com --reason "..."
..\.venv\Scripts\python -m app.domains.admin.cli resolve-notices   # ends maintenance if the console is unreachable
```

Sign in again; "Admin console" appears in the account menu. Changes ask for your password.

## Retention, deletion ledger and backups
The worker queues `privacy.maintenance` once per UTC day (retention, inactive accounts, expired
exports, log pruning, orphan-file sweep, ledger pruning). Manual commands (from `backend`):

```powershell
..\.venv\Scripts\python -m app.domains.privacy.cli maintenance
..\.venv\Scripts\python -m app.domains.privacy.cli ledger-status
..\.venv\Scripts\python -m app.domains.privacy.cli apply-ledger [FILE ...]   # after a restore only
..\.venv\Scripts\python -m app.ops.backup keygen | create | verify BUNDLE | restore ... | drill
```

`var/ledger/deletion-ledger.jsonl` must be kept with the backups and never edited by hand. See
docs/PRIVACY_AND_RETENTION.md and docs/BACKUP_RESTORE.md. Locally, set
`ULTRON_BACKUP_PG_CONTAINER=ultron-dev-db-1` so `pg_dump` runs inside the database container.

## Production layout (built, not deployed)

Public deployment waits for the Phase 6 gate and explicit developer approval. The files exist
so the layout can be reviewed and rehearsed locally first.

| File | Purpose |
|---|---|
| `Dockerfile` | One image for API and worker. Pinned base (`python:3.12.10-slim-bookworm`) and pinned dependencies, non-root user `ultron` (uid 10001), no secrets, health check on `/api/v1/health/live` |
| `compose.prod.yml` | `db` (pgvector, internal network only), `migrate` (profile, runs Alembic), `api`, `worker`, `caddy`. App containers are read-only with `/tmp` as tmpfs, all capabilities dropped, `no-new-privileges`, memory limits. Only Caddy publishes 80/443 |
| `deploy/Caddyfile` | TLS (automatic ACME certificates), HSTS, compression, 25 MB request cap, proxy to `api:8000` |
| `.dockerignore` | Keeps `.env*`, `var/`, tests, docs and git history out of the image |

Uvicorn trusts `X-Forwarded-For` only because port 8000 is never published; rate limits then
see the real client IP. Do not publish 8000.

### Backups in production

The `backup` compose service (profile `backup`) is the app image plus `pg_dump`/`pg_restore`
17 from the PostgreSQL apt repository. It reads the data volume and writes bundles to
`./backups` on the host, outside the data volumes. Copy them off the VM as well.

```bash
docker compose -f compose.prod.yml --profile backup run --rm backup create
docker compose -f compose.prod.yml --profile backup run --rm backup drill
```

### Local rehearsal (2026-12-24)

The full stack was built and run on the development laptop with throwaway values
(`ULTRON_DOMAIN=localhost`) and then torn down.

| Check | Result |
|---|---|
| Image build | OK (first build about 7 minutes) |
| Migrations 0001–0014 via the `migrate` service | OK |
| Health | API healthy after fixing the health check (it must send an allowed `Host`, and startup takes over 20 s on this laptop, so `start-period` is 90 s) |
| HTTP → HTTPS redirect, HSTS, CSP, nosniff, frame denial | OK |
| Unknown `Host` header | Answered by Caddy with an empty response; never reaches the app |
| Published ports | Only Caddy (80/443). API, worker and database are internal |
| Register, log in, upload to the read-only container, worker indexing, cited search | OK |
| AI without a Groq key | Correctly reported as unavailable |
| Encrypted backup (`backup create`) | OK: file starts with `ULTRONBK`, no plaintext found |
| Restore drill (`backup drill`) | **OK**: recovery 67.7 s, data-loss window 75 s, no missing files, audit chain intact, schema at head |
| Memory at idle | API about 76 MiB, worker about 63 MiB, database about 63 MiB |

Still to do at deployment: confirm the image tags on the server, firewall rules on the VM,
off-site copy of backups, a real domain and TLS, and a rollback test.
