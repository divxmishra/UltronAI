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

## VM production layout (built, not deployed; for later)

Public deployment waits for the Phase 6 gate and explicit developer approval. The files exist
so the layout can be reviewed and rehearsed locally first.

| File | Purpose |
|---|---|
| `Dockerfile` | One image for API and worker. Pinned base (`python:3.12.10-slim-bookworm`) and pinned dependencies, non-root user `ultron` (uid 10001), no secrets, health check on `/api/v1/health/live` |
| `compose.prod.yml` | `db` (pgvector, internal network only), `migrate` (profile, runs Alembic), `api`, `worker`, `caddy`. App containers are read-only with `/tmp` as tmpfs, all capabilities dropped, `no-new-privileges`, memory limits. Only Caddy publishes 80/443 |
| `deploy/Caddyfile` | TLS (automatic ACME certificates), HSTS, compression, 25 MB request cap, proxy to `api:8000` |
| `deploy/setup-server.sh` | One-time Ubuntu 24.04 setup: updates, Docker from Docker's repository, automatic security updates, SSH keys only, host firewall 22/80/443, 2 GB swap |
| `deploy/init-env.sh` | Creates `.env.prod` (mode 600) from `deploy/env.prod.example` with fresh random secrets; prints none of them |
| `deploy/deploy.sh` | Build images tagged with the git commit, pre-deployment backup, migrate, start, HTTPS health check. `deploy.sh rollback` restarts the previous image without touching the database |
| `deploy/ultron-backup.{service,timer}` | Nightly encrypted backup at 02:30 (systemd) |
| `.dockerignore` | Keeps `.env*`, `var/`, tests, docs and git history out of the image |

Uvicorn trusts `X-Forwarded-For` only because port 8000 is never published; rate limits then
see the real client IP. Do not publish 8000.

### Backups in production

The `backup` compose service (profile `backup`) is the app image plus `pg_dump`/`pg_restore`
17 from the PostgreSQL apt repository. It reads the data volume and writes bundles to
`./backups` on the host, outside the data volumes. Copy them off the VM as well.

```bash
docker compose --env-file .env.prod -f compose.prod.yml --profile backup run --rm backup create
docker compose --env-file .env.prod -f compose.prod.yml --profile backup run --rm backup drill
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

## Render + Neon (current hosting choice, decision 0020)

`render.yaml` is a Render Blueprint for one **free** web service in Singapore. It builds the
`Dockerfile` (last stage `web`) and runs `python -m app.ops.serve`, which:
- migrates the database;
- serves on `$PORT`;
- takes the public host name from `RENDER_EXTERNAL_HOSTNAME`.

The database is a Neon free project. Differences from the VM layout:

| VM (`compose.prod.yml`) | Render free |
|---|---|
| Files on a volume | Files in the `stored_files` table (`ULTRON_STORAGE_BACKEND=database`), capped by `ULTRON_STORAGE_DB_MAX_BYTES` |
| Separate worker container | Worker thread in the web process (`ULTRON_EMBEDDED_WORKER=true`); it wakes when a job is queued |
| Caddy, own domain | Render's HTTPS on `<name>.onrender.com` |
| Gmail SMTP | SMTP is blocked; Brevo HTTPS API (`ULTRON_EMAIL_PROVIDER=brevo`), **enabled only after approval** |
| Nightly backup on the host | Backups from the developer's laptop (below) |

### Rehearsal (local, 2026-12-30)

Run in Docker with `--memory 512m --cpus 0.1`, the same environment as `render.yaml`, a
plain `postgresql://` URL, and an empty database:

| Check | Result |
|---|---|
| First start (all 17 migrations, then app start) | ready after about 6.5 min |
| Restart, schema already current (migration subprocess skipped) | live after about 5.5 min |
| The same imports with **no** CPU limit on this laptop | `import fastapi` 33 s, schema check 18 s, `import app.main` 14 s |
| Memory after start, and after sign-in + resume upload + extraction | about 87 MB / about 90 MB of 512 MB |
| Resume upload | 202; file stored in `stored_files`; the embedded worker extracted it in about 7 s (status `review`) |
| Email with Brevo not approved | refused before any network call; the ledger shows `provider_unavailable: status is candidate` |
| Liveness with a foreign Host header | 200 (exempt); every other path returns 400 |
| Graceful stop | worker thread stopped, then the server |

**These start-up times say more about the laptop than about Render.** The laptop had about
600 MB of free RAM, with other containers running. Even without a CPU limit, `import fastapi`
took 33 s, where a normal machine takes well under a second. So the times above are badly
inflated. The real cold start on Render is unknown until the first deploy. Render documents
about a minute for free instances.

Two start-up costs that are the app's own were removed: an argon2 hash at import, and running
the migration subprocess when the schema is already current. Memory and behaviour results are
reliable. Measure again after the first real deploy.

### Setting it up (the developer does these steps; never paste secrets into chat)

1. **Neon:**
   - Create a project at https://console.neon.tech in the AWS Singapore region, with
     PostgreSQL 17.
   - Copy the **direct** connection string (not the `-pooler` one).
   - Set the compute size to the minimum (0.25 CU) to save compute hours.
2. **Secrets key:** on the laptop, run `python -m app.ops.backup keygen` twice. Keep one
   output as `ULTRON_SECRETS_KEY` and one as `ULTRON_BACKUP_KEY`, in a password manager.
3. **Render:**
   - Go to https://dashboard.render.com → New → Blueprint → this GitHub repository.
   - Enter the `sync: false` values when asked: database URL, secrets key, email from,
     Brevo key (leave it empty until Brevo is approved), Groq key, Google client id and
     secret.
   - Render generates `ULTRON_SECRET_KEY`.
4. **Google sign-in:** add `https://<name>.onrender.com/api/v1/auth/google/callback` as an
   authorised redirect URI, and publish the consent screen.
5. **Check:**
   - `https://<name>.onrender.com/api/v1/health/ready` shows `database` and `pgvector`
     true.
   - Then sign in with Google, upload a resume, and open it on an Android phone.

Deploys happen when `main` changes (`autoDeploy: true`). In this repository `main` only
moves after CI is green. **Rollback:** in Render, Deploys → pick the previous deploy →
Rollback. Migrations are additive, so older code runs against the newer schema.

### Backups from the laptop

Render's disk is temporary, so backups are made on the laptop. In PowerShell, from
`backend`, set these values for this terminal only; they are not saved:

```powershell
$env:ULTRON_DATABASE_URL = "<Neon direct URL>"      # typed here, never saved in a file
$env:ULTRON_STORAGE_BACKEND = "database"
$env:ULTRON_BACKUP_KEY = "<backup key>"
$env:ULTRON_BACKUP_PG_CONTAINER = "ultron-dev-db-1"  # borrows pg_dump 17 from the dev container
..\.venv\Scripts\python -m app.ops.backup create
```

To check that a bundle restores, use the **local** dev PostgreSQL, not Neon. `drill` would
build its scratch copy on the source server and use up Neon's 1 GB.

```powershell
docker exec ultron-dev-db-1 sh -c 'createdb -U "$POSTGRES_USER" ultron_restore_check'
# --database-url: the local ULTRON_DATABASE_URL from .env with the database name changed
# to ultron_restore_check (never the Neon URL).
..\.venv\Scripts\python -m app.ops.backup restore <bundle.ubk> `
  --database-url "<local URL ending in /ultron_restore_check>" `
  --storage-dir ..\var\restore-check
```

The output must show `"ok": true`, with no missing file references and the audit chain
intact.

- The bundle contains the database, with every stored file inside it, plus the
  deletion-ledger file. It is written to `var/backups`.
- Copy bundles off the laptop too, for example to a USB drive. The bundles are encrypted.

## Deploying to a VM (runbook)

Needs the developer's explicit approval at the time (CLAUDE.md §0, Phase 6). Everything below
runs on the developer's own accounts. No credentials are ever shared in a chat.

1. **OCI console** (Always Free only, never upgrade to Pay As You Go):
   - Create an **Ampere A1** instance with Ubuntu 24.04, 2 OCPU, 12 GB RAM, and your SSH public
     key. If you see "Out of capacity", retry later or in another availability domain.
   - VCN → Security List → add ingress TCP 80 and 443 from `0.0.0.0/0`. SSH (22) is already
     open.
2. **DNS:** point your domain (or a free DuckDNS subdomain) at the instance's public IP.
3. **On the VM:**
   ```bash
   sudo git clone https://github.com/divxmishra/UltronAI.git /opt/ultron
   sudo chown -R "$USER" /opt/ultron && cd /opt/ultron
   sudo bash deploy/setup-server.sh        # then log out and back in
   deploy/init-env.sh your.domain          # creates .env.prod, prints no secrets
   nano .env.prod                          # SMTP, Groq, Google values (optional)
   deploy/deploy.sh
   sudo cp deploy/ultron-backup.service deploy/ultron-backup.timer /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now ultron-backup.timer
   ```
4. **Google sign-in:** add `https://your.domain/api/v1/auth/google/callback` as an authorised
   redirect URI on the OAuth client.
5. **First admin:** register and verify your account in the app, then:
   ```bash
   docker compose --env-file .env.prod -f compose.prod.yml exec -w /app/backend api \
     python -m app.domains.admin.cli grant --email you@example.com --perm all
   ```
6. **Verify:** run a restore drill (`... run --rm backup drill`) and record it in
   `docs/BACKUP_RESTORE.md`. Copy `backups/` off the VM.

Updates: `git pull && deploy/deploy.sh`. If the health check fails: `deploy/deploy.sh rollback`.
