# 0003 — Data access: SQLAlchemy 2 (sync) + psycopg 3 + Alembic

- **Date:** 2026-12-15
- **Status:** Accepted

## Options
1. SQLAlchemy 2 **async**, with asyncpg or async psycopg.
2. SQLAlchemy 2 **sync** with psycopg 3, running in FastAPI's threadpool. **(chosen)**
3. SQLModel or raw psycopg.

## Rationale
- Async psycopg cannot use Windows' default Proactor event loop. That is a recurring source of
  local-dev breakage on the primary development OS.
- The expected load (single VM, modest users) is well within threadpool capacity. CPU-heavy and
  long work goes to background workers anyway (CLAUDE.md §11).
- SQLAlchemy 2's typed ORM, constraints and naming conventions give reviewable Alembic diffs.
- The `pgvector` Python package provides the SQLAlchemy `Vector` type for Phase 3.
- WebSocket handlers (Phase 2) call DB code through `run_in_threadpool`.

## Conventions
- Constraint naming convention is defined in `app/db/base.py`.
- One session per request (`get_db`), always closed. Multi-record changes use explicit transactions.
- Externally exposed IDs will be UUIDs (CLAUDE.md §20).
- Pool: `pool_size=5`, `max_overflow=5`, `pool_pre_ping`, and a 3 s connect timeout.
- Migrations: `backend/migrations`. Each one is tested with upgrade, then downgrade, then upgrade,
  on a scratch database (`tests/test_migrations.py`).

## Revisit
If measured concurrency (Phase 2 WebSockets) exhausts the threadpool, consider moving hot paths
to async in a Linux-only runtime.
