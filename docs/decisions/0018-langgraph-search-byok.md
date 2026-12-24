# 0018 — LangGraph workflows, global search, and own AI keys (BYOK)

- **Status:** Accepted 2026-12-24
- **Spec:** CLAUDE.md §2, §3, §11, §12, §16
- **Supersedes:** item 9 of 0009 ("LangGraph is deferred")

## Question

How should the locked LangGraph stack, the global search requirement and optional BYOK be
built without adding a cost, a new data flow, or a second source of truth?

## Decisions

### 1. LangGraph (`backend/app/agents/`)

- `langgraph==1.3.6` (MIT), pinned with its dependencies in `requirements.txt`. It has no
  network calls of its own.
- **Tracing is forced off.** `app/agents/__init__.py` sets `LANGSMITH_TRACING`,
  `LANGCHAIN_TRACING_V2` and `LANGCHAIN_TRACING` to `false` before LangGraph loads, so no
  prompt or passage can leave the server through LangSmith. A test checks this.
- **Supervisor.** `supervisor.dispatch` runs only tasks listed in `SPECIALISTS`; unknown
  tasks are refused. Free-form agent actions don't exist.
- **Specialists with an AI step are graphs.** Learning/RAG summary
  (`prepare → generate → ground`) and quiz (`prepare → generate → validate → persist`).
  - `prepare` runs every deterministic check (AI available, documents owned and ready, quiz
    limit) before any provider call.
  - `ground`/`validate` drop output the cited passages do not support.
  - Only `persist` writes. The LLM never decides what is stored.
- **Specialists without an AI step stay as plain services** for now: profile, career,
  interview planning/runtime/evaluation, coaching and progress. Wrapping deterministic code in
  a graph adds nothing. Each one moves into `SPECIALISTS` when it gains an approved AI step.
  For example, an interview evaluator needs separate approval before transcripts are sent to
  any provider.
- **No durable graph checkpointer yet.**
  - Both graphs finish inside one request. There is nothing to resume, and a checkpointer
    would store passages and model output in another place with its own retention and
    deletion rules.
  - Work that must survive interruptions is already durable and server-authoritative:
    interview sessions (state machine in Postgres) and document ingestion (Postgres job
    queue).
  - `langgraph-checkpoint-postgres` is therefore not installed.
  - **Revisit when** the first multi-step workflow needs to pause for a user (for example an
    approval inside a graph). That checkpointer will then be owner-scoped (thread id prefixed
    with the user id), content-minimised and covered by account deletion.
- **Observability.** One `agent_runs` row per run records graph, run id, user id, status,
  nodes visited, latency and a short error category. It never contains content. Provider
  calls inside a graph keep their own redacted `provider_usage` rows.

### 2. Global and contextual search (`backend/app/domains/search/`)

- `GET /api/v1/search?q=&scope=` with scopes `all`, `career`, `interview`, `learning`,
  `progress` and `profile`. The top-bar Search dialog defaults to the area the user is in.
- Every query filters on the signed-in user's id. The only shared data is the public role
  catalogue.
- Matching is case-insensitive substring with the user's text escaped (`%`, `_` and `\` are
  literal).
- Queries need at least 2 characters and are capped at 80. Results are capped at 5 per kind
  and 25 in total.
- Results carry titles and short labels only, never document text. Passage search with
  citations stays in the Learning Hub.
- No new index: per-user row counts are small. Revisit if measured latency needs one.

### 3. Own AI keys, BYOK (`backend/app/providers/byok.py`)

- Optional; never needed for basic use. It is offered only for approved providers (GroqCloud
  today, Learning Hub features only).
- **Encryption.** AES-256-GCM under `ULTRON_SECRETS_KEY`, a server secret separate from
  `ULTRON_BACKUP_KEY`. The associated data binds the ciphertext to the user and provider. Empty
  secret = feature unavailable.
- **Write-only.** No response contains the key, and it is never logged. Settings shows only
  "saved on" and "last used".
- **Saving.** Needs a recent sign-in confirmation and explicit consent naming the provider and
  the features that will use the key. Saving and removing are recorded as security events.
- **Policy is unchanged.** Registry approval, the env kill switch, the Admin Console kill
  switch and the privacy review all still apply. BYOK changes only whose credential is used,
  so it cannot reach an unapproved provider.
- **Accounting.**
  - Calls on a user's key are counted as `groq:byok`. They don't use the platform's shared
    free quota.
  - They are capped at 9 per minute and 500 per day per user to protect the server.
  - A wrong user key never opens the platform circuit breaker.
- **Deletion.**
  - Removing or replacing a key deletes the row and records a deletion-ledger entry
    (`provider_key`, the row id). A backup restore cannot bring the key back.
  - Each saved key is a new row, so replay never removes a newer key.
  - Account deletion cascades.
  - Exports never include keys.

## Evidence

- LangGraph 1.3.6 from PyPI, checked 2026-12-24. Dependency tree pinned in `requirements.txt`.
- Tests:
  - `backend/tests/test_agents.py`: tracing off, only listed tasks, graph shape, run recorded
    without content, checks before any provider call.
  - `backend/tests/test_search.py`: own records only, scopes, wildcards literal, bounds,
    sign-in required.
  - `backend/tests/test_byok.py`: needs a server secret, reauth, consent and a known provider;
    encrypted and never returned; bound to its owner; separate accounting; wrong key doesn't
    trip the platform circuit; both kill switches; ledgered delete and replace.
  - `e2e/test_app_search.py` and `e2e/test_app_byok.py`.

## Known limitations

- Graph checkpoints are not used (see above).
- Search is substring matching, not ranked full-text search.
- Only one BYOK provider (GroqCloud) exists, because it is the only approved LLM.
