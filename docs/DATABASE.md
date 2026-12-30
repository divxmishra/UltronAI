# Database

- **Engine:** PostgreSQL 17 + pgvector 0.8.7. Locally this runs in Docker (decision 0004).
- **Access:** SQLAlchemy 2, synchronous, with psycopg 3 (decision 0003).
- **Migrations:** Alembic in `backend/migrations`.

## Migrations

| Rev | Purpose |
|---|---|
| 0001 | Baseline: `CREATE EXTENSION vector` |
| 0002 | `users` (case-insensitive unique email), `auth_identities`, `user_sessions` (token and CSRF hashes only), `one_time_tokens` (hash, expiry, single-use, sign-up-bound password hash), `rate_limit_buckets`, `security_events`, `email_deliveries` (no bodies) |
| 0003 | Profile with provenance: `profiles`, `education_entries`, `experience_entries`, `projects`, `skills`, `certifications`, `profile_events`; `career_goals`; career: `job_sources`, `job_source_runs`, `jobs`, `job_status_events`, `job_feedback`, `saved_jobs`, `match_records` |
| 0004 | `resumes`, `resume_versions`; Postgres job queue `background_jobs` |
| 0005 | `interview_sessions`, `interview_events` (idempotency), `interview_turns`, `interview_reports`, `interview_disputes` |
| 0006 | `learning_documents`, `document_chunks` (generated `tsvector` + GIN index), `learning_queries` |
| 0007 | `provider_usage` (metadata only, no content), `provider_circuits` |
| 0008 | `interview_turns.input_mode`, `interview_turns.stt_confidence` |
| 0009 | `practice_attempts` (speaking practice text and `comm-v1` metrics; no audio) |
| 0010 | `roadmaps` (one per goal), `roadmap_versions` (proposed/accepted/rejected/superseded, basis, tasks, diff), `roadmap_task_progress` (per user and task key) |
| 0011 | `admin_grants`, `admin_audit_events` (hash chain; trigger blocks UPDATE and DELETE before 365 days), `feedback_issues`, `provider_controls` |
| 0012 | `deletion_ledger` (identifiers only, no foreign keys), `export_requests`, `retention_settings`, `users.inactivity_notice_at` |
| 0013 | `incidents` (service notices; no personal data), `notification_states` (preferences and dismissed ids only) |
| 0014 | `learning_quizzes` (questions with their cited chunk, answers kept server-side), `learning_quiz_attempts` (answers, score, per-topic counts) |
| 0015 | `user_provider_keys` (own AI keys: AES-256-GCM nonce + ciphertext bound to user and provider; one row per saved key) |
| 0016 | `agent_runs` (graph, run id, status, nodes, latency, error category; no content, no foreign key) |
| 0017 | `stored_files` (key, namespace, size, bytes, created_at). Used only with `ULTRON_STORAGE_BACKEND=database`, the Render setup in decision 0020. The same opaque keys as on disk, with no file names or owner. Ownership stays on the referencing rows |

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
