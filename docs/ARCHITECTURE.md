# Architecture

A modular monolith: one FastAPI application serves the versioned API, WebSockets (Phase 2) and
the static frontend. Background workers (Phase 1/3) are separate processes running the same
codebase. On hosts with one free web service (Render, decision 0020), the same worker loop
runs as a thread inside the API process (`ULTRON_EMBEDDED_WORKER=true`), and file bytes live
in PostgreSQL (`ULTRON_STORAGE_BACKEND=database`). See ULTRON_AI_Explained.md §4 for the full target picture.

## Repository layout

```
backend/
  app/
    main.py            app factory: middleware, error handlers, API router, static mount
    core/              config (env), logging (JSON, request IDs), errors (envelope), middleware
    db/                SQLAlchemy engine/session, declarative base + naming conventions
    api/v1/            versioned routers (health so far)
    providers/         approved-provider registry + catalogue (no adapters yet)
    domains/           feature modules, added per phase
  migrations/          Alembic (baseline 0001: pgvector extension)
  tests/               pytest: unit + integration
frontend/
  index.html           landing page
  privacy.html, browsers.html, app/index.html (Phase 0 placeholder for the app shell)
  css/                 tokens.css → base.css → page CSS
  js/core/             shared modules (theme)
  js/pages/            one entry module per page
  icons/, manifest.webmanifest
e2e/                   Playwright + axe browser tests
scripts/               dev utilities (icon generation)
docs/                  this documentation; docs/decisions/ holds decision records
compose.dev.yml        local Postgres+pgvector (and optional Mailpit)
```

## Request pipeline (current)

```
client → RequestContextMiddleware (request ID, security headers, minimal access log)
       → TrustedHostMiddleware
       → /api/v1/* routers  |  /api/* unknown → JSON 404  |  /* static frontend
       → error handlers → {"error": {code, message, request_id}}
```

## Module boundaries (from CLAUDE.md §11)

| Layer | Owns |
|---|---|
| `domains/*` services (deterministic Python) | permissions, ownership, eligibility, scoring arithmetic, quotas, validation, state transitions |
| `agents/*` (LangGraph) | orchestration only. `supervisor.dispatch` runs allow-listed tasks; the Learning/RAG summary and quiz graphs check first, generate, then drop unsupported output. Every run gets a redacted `agent_runs` row. Tracing is forced off (decision 0018) |
| `providers/*` | every external call, behind the registry gate (approved, ₹0, privacy-passed, not killed) |
| `workers/*` | parsing, chunking, embeddings, scheduled refresh (bounded, idempotent) |
| PostgreSQL | durable domain records. No LangGraph checkpointer is used yet: graphs finish in one request (decision 0018). |

## Design system

Tokens are in `frontend/css/tokens.css`:
- Colour: dark default, plus light and system.
- Type scale, spacing (4 px base), radius, elevation, motion.
- Reduced motion zeroes the motion durations.

Shared components are in `base.css`: buttons (primary, secondary, ghost), badge, card,
segmented control, skip link, focus ring.

Contrast (WCAG 2.2 AA, verified by axe in both themes):

| Pair | Dark | Light |
|---|---|---|
| text / bg | #F8FAFC / #0B0F19 ≈ 18:1 | #0F172A / #F8FAFC ≈ 17:1 |
| muted / surface | #A5B4C8 / #111827 ≈ 8:1 | #475569 / #FFF ≈ 7.6:1 |
| accent fill + ink | #38BDF8 + #0B0F19 ≈ 9:1 | #0369A1 + #FFF ≈ 5.9:1 |

Indigo (`--c-accent-2`) is used only for decoration and fills, never for text on the background.
In the dark theme it reaches only about 3.8:1 against the background.

## Primary navigation (Phase 1 app shell)

Exactly five destinations: Dashboard, Career Intelligence, Interview Studio, Learning Hub,
Progress. Desktop uses a sidebar and mobile uses a bottom bar. Profile and Settings live in the
account menu. The Admin Console is a separate, permission-gated area.
