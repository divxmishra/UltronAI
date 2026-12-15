# 0004 — Local PostgreSQL + pgvector via Docker Compose (memory-capped)

- **Date:** 2026-12-15
- **Status:** Accepted for local development. The production database decision is still open
  (CLAUDE.md §25 item 2).

## Context
The developer laptop has about 7.8 GB RAM. Docker Desktop's WSL2 VM reports 4 GB. Building pgvector
natively on Windows needs MSVC build tools.

## Decision
- Image: `pgvector/pgvector:0.8.7-pg17-trixie` (checked on Docker Hub, 2026-12-15).
  - pgvector 1.0.0 was just released. 0.8.7 on PostgreSQL 17 is the mature choice, and
    upgrading is a later, tested decision.
- Postgres runs with `mem_limit: 384m`, `cpus: 1.0`, `shared_buffers=64MB`, `max_connections=30`.
  It measured about 47 MiB idle.
- The port is bound to **127.0.0.1 only** (5433, which avoids clashing with any local 5432).
- Mailpit (local email capture, `axllent/mailpit:v1.35.1`, capped at 64m) sits behind the
  `mail` profile and is started only when needed (Phase 1 auth emails).
- The FastAPI app runs from the venv, not a container, during development. This saves RAM and
  gives fast reload.
- Credentials are generated into `.env` locally. `.env` is git-ignored.

## Not done
`%USERPROFILE%\.wslconfig` was not modified, because it is a machine-wide setting. Docs explain how
to cap the WSL VM (for example `memory=3GB`) if the developer wants to.

## Revisit
In Phase 5/6, when the production database hosting is decided.
