# ULTRON AI

An AI-powered career, learning and real-time interview intelligence platform. It is in active
development and **not publicly deployed**.

- Engineering rules (authoritative): [CLAUDE.md](CLAUDE.md)
- Product and architecture reference: [ULTRON_AI_Explained.md](ULTRON_AI_Explained.md)
- Current status, requirement by requirement: [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md)

## Stack
Python 3.12 · FastAPI · SQLAlchemy 2 + Alembic · PostgreSQL 17 + pgvector · HTML5/CSS3/ES modules
(no build step) · Docker Compose (local DB only) · pytest + Playwright + axe-core.
LangGraph and the AI provider adapters arrive in Phase 1 and later.

## Local setup (Windows 11)

Prerequisites: Python 3.12 (see [decision 0001](docs/decisions/0001-python-3.12-runtime.md)),
Docker Desktop, Git, and Microsoft Edge or Chrome for browser tests.

```powershell
# 1. Python environment
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt

# 2. Configuration: copy the template, then replace every "change-me" value
Copy-Item .env.example .env
.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"   # use for secrets

# 3. Database (Docker Desktop must be running)
docker compose -f compose.dev.yml up -d db
.venv\Scripts\alembic -c backend\alembic.ini upgrade head

# 4. Run the app at http://127.0.0.1:8000
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload
```

To open the app from an Android phone on the same Wi-Fi, add `--host 0.0.0.0`, add the laptop's
LAN IP to `ULTRON_ALLOWED_HOSTS`, and allow the port in Windows Firewall for **Private** networks
only. Undo this afterwards.

## Checks

```powershell
.venv\Scripts\python -m pytest              # backend unit + integration (DB must be up)
.venv\Scripts\python -m pytest e2e          # browser tests (installed Edge, headless)
.venv\Scripts\ruff check . ; .venv\Scripts\ruff format --check .
.venv\Scripts\mypy
.venv\Scripts\pip-audit -r requirements.txt
```

## Stop and free memory

```powershell
docker compose -f compose.dev.yml --profile mail down    # keeps data (named volume)
docker compose -f compose.dev.yml down -v                 # also DELETES local DB data
```

More detail is in [docs/OPERATIONS.md](docs/OPERATIONS.md) and [docs/TESTING.md](docs/TESTING.md).
