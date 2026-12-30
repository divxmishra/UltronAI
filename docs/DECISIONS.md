# Decision log

Full records live in `docs/decisions/`. Each one has the question, options, evidence URLs with
dates, the decision, limitations and a revisit trigger.

| # | Decision | Status |
|---|---|---|
| [0001](decisions/0001-python-3.12-runtime.md) | Python 3.12.10 locally (last Windows installer), patched 3.12 image in containers | Accepted |
| [0002](decisions/0002-frontend-without-build-step.md) | HTML/CSS/ES modules, no build, strict CSP, system fonts | Accepted |
| [0003](decisions/0003-data-access-layer.md) | SQLAlchemy 2 (sync) + psycopg 3 + Alembic | Accepted |
| [0004](decisions/0004-local-database-docker.md) | Local Postgres 17 + pgvector 0.8.7 in Docker, memory-capped, loopback only | Accepted (local) |
| [0005](decisions/0005-llm-and-embedding-providers.md) | Provider research: Groq + local e5-small are candidates; Gemini free and Cerebras rejected | Research only, none approved |
| [0006](decisions/0006-landing-page-copy.md) | Landing copy adjusted for accuracy and audience | Accepted |
| [0007](decisions/0007-email-delivery.md) | SMTP adapter; local capture (dev-only); ledger without bodies; bounded retries | Accepted (dev); production provider open |
| [0008](decisions/0008-profile-matching-resume-queue.md) | Profile provenance, deterministic `match-v1`, rule-based resume extraction, Postgres job queue | Accepted (dev); catalogue is draft |
| [0009](decisions/0009-text-interview-runtime.md) | Text interview state machine, rule-based planning/follow-ups, `baseline-v1` evaluator; LangGraph deferred until an LLM node exists | Accepted (dev); question bank is draft |
| [0010](decisions/0010-learning-hub-passage-mode.md) | Learning Hub retrieval with Postgres full-text and cited passages (no generation) until an LLM/embedding provider is approved | Accepted (dev) |
| [0011](decisions/0011-on-device-voice.md) | Interview voice with browser on-device recognition (`processLocally`) and local voices only; no audio leaves the device; no cloud fallback | Accepted (dev); manual device checks pending |
| [0012](decisions/0012-deterministic-roadmaps.md) | Deterministic `roadmap-v1` with proposals, diffs and approval; shared task progress; no external links; Progress from stored records only | Accepted (dev) |
| [0013](decisions/0013-admin-console.md) | Admin Console: named permissions granted by CLI only, reauth for changes, hash-chained append-only audit, runtime provider kill switch, no private content | Accepted (dev) |
| [0014](decisions/0014-data-rights-and-backups.md) | Data rights: export ZIP, immediate account deletion, deletion ledger in DB and file replayed after restore, daily retention; encrypted backup bundles with restore drill | Accepted (dev); backups not live |
| [0015](decisions/0015-pwa-notifications-service-notices.md) | Network-first offline shell (no API caching), notices computed from own records, opt-in browser notifications without push, admin service notices and maintenance mode | Accepted (dev); device checks pending |
| [0016](decisions/0016-groq-llm-approval.md) | GroqCloud approved for LLM only (gpt-oss-120b, Zero Data Retention on, US region disclosed), quotas under the free limits, answers must be stated in the cited passage | Accepted 2026-12-23 |
| [0017](decisions/0017-google-sign-in.md) | Google sign-in via OIDC code flow with PKCE, state and nonce; claims validated, with no signature fetch (token comes straight from Google over TLS); safe account linking; Google reauth for accounts without a password | Accepted 2026-12-24; verified with a real account |
| [0018](decisions/0018-langgraph-search-byok.md) | LangGraph supervisor + Learning/RAG specialist graphs (tracing forced off, no checkpointer until a workflow must pause), owner-only global search, optional encrypted own AI keys under the same provider policy | Accepted 2026-12-24 |
| [0019](decisions/0019-gmail-smtp-email.md) | Production email via Gmail SMTP with an app password (developer's own account), From = that address, ~500/day | Accepted 2026-12-24 |
| [0020](decisions/0020-render-neon-hosting.md) | Host on Render free web service + Neon free PostgreSQL (Singapore): files in the database, worker in the web process, email over Brevo HTTPS (Brevo not yet approved) | Accepted 2026-12-29 (Brevo pending) |

## Open verification tasks (CLAUDE.md §25)

| # | Topic | Needed by | State |
|---|---|---|---|
| 1 | OCI Always Free eligibility and capacity | Phase 6 | Not possible for now: needs a credit card the developer does not have (0020) |
| 2 | Production database hosting | Phase 5 | Neon free PostgreSQL + pgvector, Singapore (0020) |
| 3 | Independent backup destination | Phase 5 | Encrypted backups made from the developer's laptop (0020); an off-laptop copy is still open |
| 4 | LLM providers | Phase 1 | Research done (0005), needs account check and benchmark |
| 5 | Embedding providers | Phase 3 | Research done (0005), needs benchmark |
| 6 | Speech-to-text providers | Phase 2 | On-device browser recognition chosen (0011). Cloud STT (Groq Whisper) still only a candidate; Hindi/Hinglish not benchmarked |
| 7 | Text-to-speech providers | Phase 2 | On-device browser voices only (0011). Groq TTS excluded (preview only) |
| 8 | Email provider | Phase 1 (local: Mailpit) / Phase 5 (production) | Gmail SMTP approved for a VM (0019); on Render free SMTP is blocked, Brevo HTTPS built and awaiting approval (0020) |
| 9 | Job sources | Phase 1 | Framework done (0008); no source enabled — each needs evidence + developer approval |
| 10 | Code execution | — | Disabled. `Settings.code_execution_enabled` is hard-wired to False |
| 11 | Browser support | Phase 2/5 | Headless Edge and Chromium in tests. On-device recognition is desktop Chrome 139+ only (0011); real-device checks pending |
| 12 | Legal and privacy review (India) | Phase 6 | Not started |

## Planned decisions (made when the phase needs them)
- LangGraph checkpointer: Postgres-backed and owner-scoped, introduced with the first workflow that must pause for the user (see 0018).
