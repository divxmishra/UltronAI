# Database

- **Engine:** PostgreSQL 17 + pgvector 0.8.7. Locally this runs in Docker (decision 0004).
- **Access:** SQLAlchemy 2, synchronous, with psycopg 3 (decision 0003).
- **Migrations:** Alembic in `backend/migrations`.

## Migrations

| Rev | Purpose |
|---|---|
| 0001 | Baseline: `CREATE EXTENSION vector` |
| 0002 | `users` (case-insensitive unique email), `auth_identities`, `user_sessions` (token and CSRF hashes only), `one_time_tokens` (hash, expiry, single-use, sign-up-bound password hash), `rate_limit_buckets`, `security_events`, `email_deliveries` (no bodies) |

Commands (from the repository root):

```powershell
.venv\Scripts\alembic -c backend\alembic.ini upgrade head
.venv\Scripts\alembic -c backend\alembic.ini current
.venv\Scripts\alembic -c backend\alembic.ini revision -m "describe change" --autogenerate
```

Tests run against a separate `ultron_test` database. It is created and migrated automatically, and its tables are emptied after each integration test, so your dev data is never touched.

## Rules
- Each migration is reviewed by hand and tested with upgrade, downgrade and upgrade on a scratch
  database (`tests/test_migrations.py`).
- Destructive production migrations need explicit developer approval (CLAUDE.md §0 rule 14).
- Tables are added only when a workflow needs them (CLAUDE.md §20). The entity list in §20 is
  the target, built incrementally.
- Conventions:
  - UUID primary keys for externally exposed records.
  - `created_at` and `updated_at` (timestamptz).
  - Explicit `user_id` ownership foreign keys.
  - Named constraints (see `app/db/base.py`).
  - Version tables for formulas, rubrics, role catalogue and roadmaps.
