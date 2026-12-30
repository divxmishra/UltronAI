# ULTRON AI

An AI-powered career, learning and interview-practice platform for students, job seekers and
working professionals in India. It runs at ₹0: no paid service is used, and no paid fallback
exists.

> **Status:**
> - Feature-complete for local and private use.
> - Hosting chosen: Render free web service + Neon free PostgreSQL in Singapore
>   ([decision 0020](docs/decisions/0020-render-neon-hosting.md)).
> - Not deployed yet. The developer creates the accounts. See
>   [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

- Engineering rules (authoritative): [CLAUDE.md](CLAUDE.md)
- Product reference: [ULTRON_AI_Explained.md](ULTRON_AI_Explained.md)
- Decisions with evidence: [docs/DECISIONS.md](docs/DECISIONS.md)

## What it does

| Area | What works today |
|---|---|
| **Account** | Email and password with verification and reset, **Sign in with Google**, server-side sessions, device list, reauthentication for sensitive actions, optional **own AI key** (encrypted, never shown again) |
| **Search** | Top-bar search across your own profile, goals, interviews, documents and roadmap tasks, scoped to the area you're in |
| **Profile** | Resume upload (PDF, DOCX, PPTX, TXT, Markdown) with review-before-save extraction, or manual entry. Every fact keeps its source. Multiple resume versions and career goals |
| **Career Intelligence** | Versioned role catalogue, deterministic eligibility and 0–100 match score with the evidence shown, skill gaps. Job sources are a registry: none is enabled until its terms are verified, so no listings are invented |
| **Interview Studio** | HR, technical, project, behavioural, mixed and custom interviews; strict mode; pause and resume; recovery after a reload. Voice runs on the device (Chrome); text works everywhere. Evidence-based reports with disputes. Speaking practice in 8 modes |
| **Learning Hub** | Private library, search that answers only from the documents you choose, with clickable citations, and abstains otherwise. **AI summaries and quizzes** (GroqCloud, run as LangGraph workflows), where every point must be stated in the passage it cites; weak topics |
| **Progress** | Roadmaps that change only with your approval, and task progress kept separate from confirmed skills |
| **Admin Console** | Least-privilege roles, audited actions, provider kill switches, job-source registry, security events, system health, service notices and maintenance mode |
| **Privacy** | Data export (ZIP), account deletion, deletion ledger replayed after a restore, retention settings, raw audio never stored |
| **Operations** | Encrypted backups (AES-256-GCM), verify, non-overwriting restore, restore drill, PWA (installable, offline shell), notifications |

## Stack

Python 3.12 · FastAPI · LangGraph · SQLAlchemy 2 + Alembic · PostgreSQL 17 + pgvector · HTML5, CSS3 and
plain ES modules (no framework, no build step) · Docker Compose · Caddy · pytest, Playwright
and axe-core.

External services, each approved with a dated decision record:

| Service | Used for | Notes |
|---|---|---|
| GroqCloud (free plan) | Learning Hub summaries and quizzes | Text only, Zero Data Retention on, US region disclosed in the app. About 100 requests a day for the whole account ([0016](docs/decisions/0016-groq-llm-approval.md)) |
| Google sign-in | Optional login | `openid email profile` only ([0017](docs/decisions/0017-google-sign-in.md)) |
| Browser speech | Voice interviews | On the user's device; audio never leaves it ([0011](docs/decisions/0011-on-device-voice.md)) |

## Run it locally (Windows 11)

Prerequisites: Python 3.12, Docker Desktop and Git. Chrome or Edge is needed for voice and the
browser tests.

```powershell
# 1. Python environment
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt

# 2. Configuration: copy the template and replace every "change-me" value.
#    Never commit .env and never paste keys into chats or issues.
Copy-Item .env.example .env
.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"   # for secrets

# 3. Database and local mail capture (Docker Desktop must be running)
docker compose -f compose.dev.yml --profile mail up -d
.venv\Scripts\alembic -c backend\alembic.ini upgrade head

# 4. App and background worker, in two terminals
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload
cd backend; ..\.venv\Scripts\python -m app.worker
```

Open **http://localhost:8000/app/**. Verification and reset emails go to Mailpit at
http://localhost:8025. Port 8000 must be free: stop any other project using it first.

### Optional keys (in `.env`)

| Variable | Enables | How to get it |
|---|---|---|
| `ULTRON_GROQ_API_KEY` | AI summaries and quizzes | console.groq.com → API Keys (free plan). Turn on Zero Data Retention in Settings → Data Controls |
| `ULTRON_GOOGLE_CLIENT_ID`, `ULTRON_GOOGLE_CLIENT_SECRET` | Sign in with Google | Google Cloud → Google Auth Platform → Clients → Web application. Redirect URI `http://localhost:8000/api/v1/auth/google/callback` |
| `ULTRON_SECRETS_KEY` | Users can add their own AI key | Same command as the backup key, but a **different** value |
| `ULTRON_BACKUP_KEY` | Encrypted backups | `.venv\Scripts\python -m app.ops.backup keygen` (from `backend\`). Keep an offline copy: without it, backups can't be restored |

Without these keys the related features say "not available yet". Nothing breaks, and nothing
is sent anywhere.

To open the app from an Android phone on the same Wi-Fi:
1. Add `--host 0.0.0.0` to the uvicorn command.
2. Add the laptop's LAN IP to `ULTRON_ALLOWED_HOSTS`.
3. Allow the port in Windows Firewall for **Private** networks only.

Undo all three afterwards.

## Checks

```powershell
.venv\Scripts\python -m pytest backend\tests    # backend unit + integration (DB must be up)
$env:ULTRON_E2E_CHANNEL="chromium"; .venv\Scripts\python -m pytest e2e   # browser tests
.venv\Scripts\ruff check . ; .venv\Scripts\ruff format --check .
.venv\Scripts\mypy
.venv\Scripts\python scripts\secret_scan.py
```

Tests never use real keys: they blank them and block network calls to providers. CI (GitHub
Actions) runs all of the above on every push.

## Hosting on Render + Neon

[`render.yaml`](render.yaml) defines one free Render web service built from the
`Dockerfile`. It runs `python -m app.ops.serve`: migrations, then the API with the background
worker inside it. Uploaded files are stored in the Neon database, because Render's disk is
wiped on every restart.

The free plan sleeps after 15 minutes without visits, and waking it takes a while. Measured
times and the setup steps are in [docs/OPERATIONS.md](docs/OPERATIONS.md), "Render + Neon".

## VM production layout (rehearsed locally, kept for later)

`Dockerfile`, `compose.prod.yml` and `deploy/Caddyfile` describe a single-VM stack:
- Caddy for automatic HTTPS.
- API and worker in read-only, non-root containers.
- PostgreSQL on an internal network.
- A `backup` service for encrypted backups and restore drills.

The full stack was built and run locally on 2026-12-24:
- HTTPS and security headers worked.
- Sign-in, upload, worker indexing and search worked.
- An encrypted backup restored in 67.7 s.

See [docs/OPERATIONS.md](docs/OPERATIONS.md) and
[docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md). It is one VM, so it is **not** high
availability.

## Stop and free memory

```powershell
docker compose -f compose.dev.yml --profile mail down    # keeps data (named volume)
docker compose -f compose.dev.yml down -v                 # also DELETES local DB data
```

More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/SECURITY.md](docs/SECURITY.md) ·
[docs/PRIVACY_AND_RETENTION.md](docs/PRIVACY_AND_RETENTION.md) · [docs/TESTING.md](docs/TESTING.md) ·
[docs/API.md](docs/API.md)
