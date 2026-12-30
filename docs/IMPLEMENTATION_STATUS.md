# Implementation status

**Statuses:**
- Not started
- In progress
- Implemented: code exists
- Tested: automated tests pass
- Verified: tested plus manual check on the target devices

A requirement is "Verified" only with recorded evidence. Section numbers refer to CLAUDE.md.
"Ph" is the phase that delivers the requirement.

**Current phase:** Phase 2, voice interview (Phase 1 items blocked on the developer are listed below). Phase 0 was approved on 2026-12-16.
**Public deployment:** the developer chose Render free + Neon free on 2026-12-29 (decision 0020; OCI needs a card). Code for it is built and rehearsed locally. Not deployed yet: the developer must create the accounts. Email on Render waits for approval of Brevo.

---

## Phase log

### Hosting on Render + Neon (2026-12-29 to 2026-12-31)
**Scope (decision 0020):**
- Files: `stored_files` table and the `database` storage backend with a size cap
  (`core/storage.py`, migration 0017). Orphan sweep, admin stats and backup/restore use the
  adapter.
- Worker: runs in the web process and wakes when a job is queued (`worker.run`,
  `EmbeddedWorker`, `jobs.wakeup`).
- Start command `app/ops/serve.py`:
  - takes the host name from Render;
  - migrates only when the schema is behind;
  - serves on `$PORT`.
- Liveness is exempt from the host check. `postgres://` URLs are normalised.
- Email: Brevo HTTPS adapter (`providers/email_brevo.py`), a **candidate** until approved.
  The `gmail-smtp` registry entry fixes decision 0019, which in production would have been
  refused as development-only.
- Backups: in container mode they now target a remote database and keep `sslmode`.
  Before this, they would have dumped the local container's database.
- Start-up cost:
  - the argon2 timing hash is no longer computed at import (about 14 s at 0.1 CPU);
  - bytecode is precompiled in the image.
- `render.yaml`. The Dockerfile's default stage is now `web`.

**Tests:** `tests/test_render_hosting.py`, plus `test_provider_registry.py` updated for the
`gmail-smtp` approval. Results are in the commit and CI log for this change.

**Manual (local rehearsal):** Docker at 512 MB / 0.1 CPU, empty database:
- sign-in, resume upload into the database, embedded-worker extraction in 7 s;
- about 90 MB RAM;
- email refused while Brevo is unapproved.

Start-up times are in docs/OPERATIONS.md.

**Open:** create the Neon, Render and Brevo accounts (developer); approve Brevo or keep email
off; Google redirect URI and consent publishing; Android check on the live URL; an off-laptop
backup copy.

### Phase 0: Repository audit and foundation (2026-12-15)

**Scope:**
- Audit.
- Python 3.12 environment.
- FastAPI skeleton.
- Configuration and secrets.
- Logging, errors and security headers.
- Health checks.
- PostgreSQL + pgvector via Compose.
- Alembic baseline.
- Provider registry gate.
- Design tokens and landing page.
- Supporting pages.
- PWA manifest and icons.
- Test harness (pytest, Playwright, axe).
- Lint and type checks.
- CI workflow.
- Documentation and decision records.

**Tests run (2026-12-15, Windows 11, Python 3.12.10, Edge headless):**

| Suite | Result |
|---|---|
| `pytest` (backend, incl. integration against the local DB) | **44 passed**, 0 failed, 0 skipped |
| `pytest e2e` (23 browser tests incl. axe in both themes) | **23 passed** |
| `ruff check` / `ruff format --check` | pass |
| `mypy --strict` (18 files) | pass |
| `pip-audit -r requirements.txt` | **No known vulnerabilities found** |
| Secret scan (the real `.env` values searched in every file git would add) | **None found**; `.env`, `.venv`, artifacts excluded |
| Manual: Android phone over LAN | **not run** (needs the developer's phone) |
| Firefox | **not run** (browser not downloaded) |

**Known issues and limitations:**
- `/app/` is a placeholder page ("Sign-up isn't open yet") until the Phase 1 app shell.
- (Resolved 2026-12-16: CI ran green on GitHub.)
- No provider is approved, so no AI features can run yet (decision 0005).

### Phase 1, slice 1: auth backend + app shell (2026-12-16)

**Scope:** auth API (decision 0007 email), app shell with five destinations, auth screens, settings (name, theme, password, devices), rate-limit test scale (rejected in production), Mailpit in CI.

**Tests run (2026-12-16, Windows 11, Edge headless):**

| Suite | Result |
|---|---|
| `pytest` (backend) | **80 passed** |
| `pytest e2e` (landing + app auth, axe both themes) | **33 passed** |
| `ruff check` / `ruff format --check` / `mypy --strict` | pass |
| Manual Android check | **not run** |

**Bugs found by the tests and fixed:** router rendered twice (lost one-time tokens); account name went stale after rename; avatar contrast 4.46:1; account button label mismatch.

---

### Phase 1, slice 2: profile, resume, career foundation (2026-12-16)

**Scope:** master profile with provenance and history; goals; onboarding; resume upload → validation → background extraction (rules-v1) → review queue; deletion propagation; Postgres job queue + worker; role catalogue (draft); deterministic eligibility + match engine with score history; job-source registry and ingestion pipeline (no source enabled); Career Intelligence and dashboard UI. Decision 0008.

| Suite | Result |
|---|---|
| `pytest` (backend) | **141 passed** |
| `pytest e2e` (incl. onboarding, resume review/delete, spoofed upload, axe both themes on 7 new views) | **39 passed** |
| `ruff` / `mypy --strict` / `pip-audit` | pass / pass / no known vulnerabilities |
| Manual Android | **not run** |

**Bugs found by tests and fixed:** worker process missing model registry (FK resolution); profile-creation race on concurrent first requests (500); `[hidden]` overridden by component display rules; static-page `.page h2` margins leaking into the app; structured log fields silently dropped.

### Phase 1, slice 3: text interview runtime (2026-12-16)

**Scope:** draft question bank `questions-2026.12-draft.1` (78 questions) and deterministic seeded planner; interview models + migration 0005 (additive); server-authoritative state machine with idempotent client events, heartbeat-based interruption, pause/finishing window/idle expiry; rule-based follow-ups; bounded difficulty adaptation; baseline evaluator and reports with disputes, reassessments and comparable sessions; Interview Studio UI (setup, live session, report, history, unfinished banner, dashboard card). Decision 0009.

| Suite | Result |
|---|---|
| `pytest tests/test_interview.py` | **26 passed** (state machine, duplicates, pause/draft, reminder, strict mode, timing with clock shifted, cross-user 404s, disputes, comparison) |
| `pytest e2e/test_app_interview.py` | **5 passed** (full run with reload recovery, unfinished banner, axe both themes, screenshots 360/1366) |
| Full suites | backend **167 passed**; e2e **44 passed**; ruff, mypy clean |
| Manual Android | **not run** |

**Bugs found and fixed:** goal-based sessions read a non-existent `CareerGoal.title` (mypy caught it; regression test added); report sub-headings skipped a level (axe).

### Phase 3, slice 1: Learning Hub, passage mode (2026-12-16)

**Scope:** private document library; ingestion worker (`learning.ingest`): extract → chunk (1,200 characters, 150 overlap, page/section kept) → full-text index; grounded passage search over the selected documents with abstention; citations that open the passage in context; flags for instruction-like text; search history; deletion propagation. Migration 0006 (additive). Decision 0010.

| Suite | Result |
|---|---|
| `pytest tests/test_learning.py` | **10 passed** |
| `pytest e2e` (full, Edge and Playwright Chromium) | **48 passed**; backend **177 passed** |
| `pytest e2e/test_app_learning.py` | **4 passed** (upload → ready → cited search → abstain → delete; axe both themes; 360/1366 screenshots) |
| Manual Android | **not run** |

---

## Requirement checklist

### §0 / §22: Process and repository
| Requirement | Ph | Status | Evidence |
|---|---|---|---|
| Repository audit before coding | 0 | Verified | Audit delivered in chat, 2026-12-15 |
| Git initialised, `.gitignore`, no secrets in tracked files | 0 | Tested | `.env` ignored; secret scan clean (no commit made yet) |
| `.env.example` with placeholders only | 0 | Implemented | `.env.example` |
| Pinned dependencies | 0 | Implemented | `requirements*.txt` |
| Required docs present and current | 0 | Implemented | `docs/*` |
| Decision records with evidence and dates | 0 | Implemented | `docs/decisions/0001–0006` |
| CI: lint, type, test, audit | 0 | Tested | `.github/workflows/ci.yml`, green on GitHub Actions |

### §2: Locked stack
| Requirement | Ph | Status | Evidence |
|---|---|---|---|
| Python 3.12 | 0 | Verified | decision 0001; `.venv` reports 3.12.10 |
| FastAPI + Pydantic | 0 | Tested | `backend/app` |
| SQLAlchemy + Alembic decision recorded | 0 | Tested | decision 0003; migration round-trip test |
| PostgreSQL + pgvector (local) | 0 | Tested | `compose.dev.yml`; readiness test checks the `vector` extension |
| HTML/CSS/ES modules, no framework, no build | 0 | Tested | `frontend/`; e2e |
| LangGraph supervisor and specialists | 1 | Tested | `app/agents/`: supervisor with an allow-list, Learning/RAG summary and quiz graphs, tracing forced off; decision 0018; `test_agents.py` |
| LangChain where beneficial | 1 | Decided: not needed | Only `langchain-core` (a LangGraph dependency). Provider calls stay in our own adapters (§11 "centralise adapters") |
| DeepEval + deterministic tests | 1 | Deterministic: Tested. DeepEval: Not used | DeepEval's metrics need an LLM judge; the only approved LLM has a 100/day free limit, and judging would spend it. Deterministic grounding checks (`study.support`) cover the AI output instead. Revisit with a second approved LLM |
| Modular monolith | 0 | Implemented | `docs/ARCHITECTURE.md` |
| Approved-provider registry, kill switch, no paid fallback | 0 | Tested | `providers/registry.py`, 15 tests |
| Provider research with evidence | 0 | Tested | decisions 0005, 0011, 0016 (GroqCloud approved for LLM), 0017 |

### §3: Navigation and structure
| Requirement | Ph | Status |
|---|---|---|
| Exactly five primary destinations (sidebar on desktop, bottom bar on mobile) | 1 | Tested (e2e: desktop sidebar, 360 px bottom bar, 44 px targets) |
| Profile and Settings in the account area; Admin separate and hidden | 1/4 | Tested (e2e): account menu; Admin link only for admins, every admin API permission-checked (`test_admin.py`, `test_app_admin.py`) |
| Dashboard: next action, goal, matches, interviews, learning, approvals, honest empty states | 1 | Tested (e2e): next action from real profile state, primary-goal fit; interviews/learning pending |
| Global and contextual permission-aware search | 1–5 | Tested: `GET /search` (own records + public role catalogue, scopes, bounded); top-bar dialog defaults to the current area (`test_search.py`, `e2e/test_app_search.py`) |

### §4: UI/UX and accessibility
| Requirement | Ph | Status | Evidence |
|---|---|---|---|
| Design tokens (colour, type, spacing, radius, elevation, motion, focus) | 0 | Tested | `css/tokens.css`; axe contrast checks |
| Dark, light and system themes | 0 | Tested | theme picker e2e |
| Mobile-first responsive layout (360–1366 px) | 0 | Tested | no horizontal scroll, above-the-fold e2e |
| Keyboard navigation, visible focus, skip link | 0 | Tested | skip-link e2e (landing only) |
| WCAG 2.2 AA automated checks | 0 | Tested | axe, 0 violations on 4 pages × 2 themes |
| Reduced motion | 0 | Implemented | CSS `prefers-reduced-motion` |
| Reusable documented components | 0 | In progress | `base.css`; app components come in Ph 1 |
| Error states: plain language, preserve input, reference ID | 0 | In progress | API envelope done; UI in Ph 1 |
| Contextual, dismissible, replayable walkthroughs | 1 | Not started | |
| Visual regression for critical flows | 1 | Not started | screenshots only so far |

### Landing page (developer spec, 2026-12-15)
| Requirement | Status | Evidence |
|---|---|---|
| Top bar: wordmark, How It Works, Log In, Get Started Free, always visible | Tested | e2e above-the-fold at 4 widths |
| Hero: headline, subheadline, 2 CTAs, 3 badges | Tested | e2e |
| Live preview card (status pill, CSS waveform, question, voice/text toggle) | Implemented | screenshots reviewed |
| 4 pillars, 3 steps, privacy strip, footer links | Tested | link-resolution e2e |
| Copy adjusted for accuracy | Verified (approved) | decision 0006 |
| No external JS, no fabricated numbers | Tested | CSP plus no-external-links e2e |
| PWA manifest | Tested | manifest test |
| Landing claims re-verified before launch | Not started (Ph 6) | decision 0006 list |

### §5: Auth and onboarding (Phase 1)
| Requirement | Status |
|---|---|
| Email/password with argon2id, verification, reset tokens, anti-enumeration | Tested (API 26 tests; UI e2e: signup→verify, reset, existing-email) |
| Google sign-in | Tested with a mocked Google (17 backend tests, e2e for the hidden button and error messages). OAuth client created by the developer 2026-12-24 (decision 0017). **Manually verified 2026-12-24**: the developer signed in with their real Google account on Windows (localhost) |
| Server-side sessions, HttpOnly/Secure/SameSite, CSRF, revocation, device list | Tested (API + UI e2e for settings and devices) |
| Rate limiting, reauthentication for sensitive actions, no public admin signup | Tested (API); there is no admin signup route |
| Email delivery: local capture, idempotent, bounded retries (decision 0007) | Tested; production provider not selected |
| Adaptive onboarding (resume or manual, skippable, progress) | Tested (e2e manual path; resume path via /profile/resume) |
| First-use guidance (interview, Learning Hub, career, returning user) | Tested (dismissible tips, `role=note`, replay from Settings → "Show tips again"; dashboard next action covers pending roadmap reviews). Optional demo interview not built |

### §6: Profile and resume (Phase 1)
| Requirement | Status |
|---|---|
| Master profile (education statuses, skills, experience, projects, certifications, preferences) | Tested (API + e2e) |
| Original grading preserved; no unverified conversion | Tested |
| Multiple resume versions; preferred resume per role | Versions: Tested. Preferred-per-goal field exists, UI not built |
| PDF, DOCX, TXT, PPTX, MD upload with signature validation | Tested (incl. macro, zip bomb, entity bomb, spoofed type, encrypted) |
| Extract → normalise → compare → flag → review → confirm, with provenance | Tested (rules-v1; no LLM yet) |
| Declared, document-supported and corroborated evidence levels; skill confidence | Tested (corroborated: no mechanism yet) |
| Interaction-derived proposals require approval | Implemented (`propose_fact` source=interaction); no producer yet |
| Field edit and history; resume deletion removes exclusively derived facts | Tested |
| Changes trigger match recalculation and a roadmap proposal diff | Matches: recalculated on read with history. Roadmap diff: Ph 4 |

### §7: Career Intelligence (Phase 1)
| Requirement | Status |
|---|---|
| Source registry with permission evidence, health and kill switch | Tested (model + pipeline); admin UI Ph 4 |
| Verified permitted job-source adapters (none verified yet) | Blocked: needs permission evidence + developer approval |
| Exclusion rules (government, commission-only, unpaid full-time, fee-charging) | Tested |
| Freshness (`posted_at`, `last_verified_at`); status separate (active, closed, expired, unknown) | Tested |
| Deduplication | Tested |
| Versioned role catalogue | Implemented — **draft**, unreviewed (shown as such) |
| Deterministic eligibility engine (unknown stays unknown) | Tested |
| Deterministic versioned 0–100 match score | Tested (`match-v1`) |
| AI explanation layer separate from facts | Deterministic explanations done; AI layer blocked on provider |
| Feedback, saved jobs, manual status tracking | Tested (API); UI shown only when listings exist |

### §8: Goals and roadmaps (Phase 4)
| Requirement | Status |
|---|---|
| Multiple goals, one primary, shared foundations | Tested (task progress keyed by skill, shared across roadmaps) |
| Evidence-based roadmap with tasks (objective … assessment) | Tested: deterministic `roadmap-v1` from the match result; every task has objective, instructions, deliverable, difficulty, hours, assessment, prerequisites (decision 0012) |
| Verified free resources, no fabricated links | Partial: no external links at all; links only to ULTRON features. A curated, checked free-resource list needs developer review |
| Scheduling, missed-task recovery, approval diffs | Tested (hours per week, due dates, overdue, reschedule from today; proposals with added/removed diff; accept/reject) |
| Learning progress vs demonstrated proficiency vs confirmed skill | Tested: task completion never touches the profile; per-skill learning count vs "in confirmed profile" shown separately. Demonstrated proficiency needs an approved evaluator |
| Learning-to-roadmap links, quizzes | Partial: tasks link to Learning Hub/Speaking practice/Interview Studio; quizzes need an LLM |
| Live vacancy patterns in roadmaps | Blocked: no approved job source |

### Phase 2, slice 1: on-device voice and provider guard (2026-12-16)

**Scope:** provider guard (`app/providers/guard.py`): registry gate → circuit breaker → DB-backed quotas and per-user fair use → bounded retries; metadata-only usage records (migration 0007). Interview voice mode with browser on-device recognition (`processLocally = true`) and local read-aloud voices; consent, mic check with level meter, editable transcript, interruptible read-aloud, speed control, language-pack install, text fallback; answers record `input_mode` and STT confidence (migration 0008). Registry entry `browser-on-device-speech` (browser-only; the server never calls it). Decision 0011.

| Suite | Result |
|---|---|
| `pytest` (backend, full) | **190 passed** (incl. 11 guard tests, 2 new voice tests) |
| `pytest e2e` (full, Playwright Chromium) | **50 passed** |
| `pytest e2e/test_app_voice.py` (Edge and Chromium) | **2 passed** (scripted on-device recogniser + fake mic: consent, mic check, dictation with `processLocally`, edit, submit, no mic after reload, report note; cloud-only browser → text fallback) |
| ruff, ruff format, mypy | clean |
| Manual: real Chrome microphone, Hindi/Hinglish, Android | **not run** |

**Known issues:** works on desktop Chrome 139+ only; other browsers (incl. Android) get text mode. Recognition quality is not benchmarked. `provider_usage.user_id` has no foreign key, so account deletion (Ph 5) must purge it explicitly.

---

### Phase 2, slice 2: speaking practice (2026-12-16)

**Scope:** `coaching` domain: prompt bank `prompts-v1` (draft, original text, English/Hindi/Hinglish), `comm-v1` metrics (deterministic, versioned; no accent, personality or confidence inference; code-switching not penalised), attempts with history and delete (migration 0009, bounded to 500 per user). Frontend `#/interview/practice` with on-device voice (same rules as decision 0011), mic check with "Continue anyway", speaking-time pace. Mic check fix: float level measurement, device name shown, never locks voice out.

| Suite | Result |
|---|---|
| `pytest tests/test_coaching.py` | **8 passed** |
| `pytest e2e/test_app_practice.py e2e/test_app_voice.py` (Chromium) | **8 passed** (text flow, delete, axe dark/light, 360 px no overflow, on-device dictation in practice, silent mic) |
| Manual (real microphone, Android) | **not run** |

---

### Phase 4, slice 1: roadmaps and Progress (2026-12-17)

**Scope:** `roadmap` domain (migration 0010: `roadmaps`, `roadmap_versions`, `roadmap_task_progress`): proposals with basis and diff, accept/reject, update-available detection, shared task progress, schedule and reschedule. `progress` domain: one read-only overview from stored records. Frontend `#/career/roadmap?goal=` (short "next tasks" list, details on demand) and `#/progress` (replaces the placeholder). Decision 0012.

| Suite | Result |
|---|---|
| `pytest tests/test_roadmap.py tests/test_progress.py` | **7 passed** |
| `pytest e2e/test_app_roadmap.py` (Chromium) | **4 passed** (approve, progress, profile change → diff → reject, Progress page, axe dark/light, 360 px) |
| Manual Android | **not run** |

---

### Phase 4, slice 2: Admin Console and feedback (2026-12-17)

**Scope:** `admin` domain (migration 0011: `admin_grants`, `admin_audit_events` with append-only trigger, `feedback_issues`, `provider_controls`), CLI `python -m app.domains.admin.cli`, `/api/v1/admin/*`, `/api/v1/feedback`, frontend `#/admin` (tabs by permission, password dialog for sensitive actions) and a feedback panel in Settings. Decision 0013.

| Suite | Result |
|---|---|
| `pytest tests/test_admin.py` | **6 passed** |
| `pytest e2e/test_app_admin.py` (Chromium) | **3 passed** (grant via CLI, sensitive action needs password, restriction ends the session, feedback flow, axe dark/light on every tab) |
| `pytest` (backend, full) | **211 passed**; ruff, ruff format, mypy clean |
| `pytest e2e` (full, Playwright Chromium) | **63 passed** |

Fixes found by the full run: the app now sends you to sign-in when the server ends the session (expiry, revocation, restriction) instead of leaving a broken page; the admin tables got a named action column and a proper heading order; the dashboard's next step after confirming a profile is now "Plan your path to …" (roadmap) rather than the score, and the onboarding e2e was updated to match that intended change.

---

### Phase 5, slice 1: data rights, retention and backups (2026-12-17)

**Scope:** `privacy` domain (migration 0012: `deletion_ledger`, `export_requests`, `retention_settings`, `users.inactivity_notice_at`), `/api/v1/account/data|retention|exports|delete`, ledger entries on every user delete route, daily `privacy.maintenance` job, `app.ops.backup` (encrypted bundles, verify, restore, drill), Settings → Data and privacy, 401 → sign-in redirect. Decision 0014. New dependency: `cryptography==51.0.1`.

| Suite | Result |
|---|---|
| `pytest tests/test_privacy.py` | **16 passed** |
| `pytest tests/test_backup.py` (tools in the DB container) | **11 passed** (encryption tamper cases, rotation, backup → later deletion → restore with ledger replay, refusal to overwrite, checksum mismatch) |
| `pytest e2e/test_app_privacy.py` (Chromium) | **4 passed** (export download, retention saved, delete account, axe dark/light incl. dialog) |
| Restore drill on the e2e database | **ok**, 31.4 s, 0 missing files, 0 ledger failures (docs/BACKUP_RESTORE.md) |

---

### Phase 5, slice 2: PWA, notifications, service notices (2026-12-17)

**Scope:** `/sw.js` (network-first offline shell; `/api/` never cached), `core/pwa.js` (offline notice, safe update prompt, install prompt), `core/notifications.js` (bell, browser notifications opt-in), `ops` domain (migration 0013: `incidents`, `notification_states`), `/api/v1/status`, `/api/v1/notifications`, `/api/v1/admin/incidents`, maintenance guard, admin CLI `revoke-sessions` and `resolve-notices`, Settings → Notifications and Install app. Decision 0015.

| Suite | Result |
|---|---|
| `pytest tests/test_ops.py` | **4 passed** |
| `pytest e2e/test_app_pwa.py` (Chromium) | **5 passed** (offline shell without private data, bell + dismiss + axe, maintenance round trip, settings dark/light axe) |

Manual checks still needed: install on Android and Windows, the update prompt after a real deploy, browser notifications.

### Phase 3, slice 2: AI summaries and quizzes, LLM adapter, production files (2026-12-17)

**Scope:** `app/providers/llm.py` (JSON-only, Pydantic-validated, guarded; Groq transport via stdlib), `learning/study.py` (summaries, quizzes, attempts, weak topics), migration 0014, ledger kind `learning_quiz`, export includes quizzes and attempts, document deletion removes its quizzes, `frontend/js/features/learning/study.js` (kept across library polling so a quiz in progress is never wiped). `scripts/secret_scan.py` added to CI. `Dockerfile`, `compose.prod.yml`, `deploy/Caddyfile`, `.dockerignore`.

| Suite | Result |
|---|---|
| Backend full suite (before this slice's study code) | **242 passed** |
| `pytest tests/test_learning_study.py` | **10 passed** (fake approved provider; real catalogue has no usable LLM) |
| `test_learning`, `test_privacy`, `test_migrations`, `test_backup`, `test_ops` | **52 passed** |
| `alembic check` against a migrated DB | No drift |
| E2E auth, interview, learning, profile, pwa (Chromium) | **30 passed**. A full run done at the same time as the backend suite had 7 registration timeouts from load; they passed when rerun on their own |
| ruff, ruff format, mypy (101 files), secret scan | Clean |

Not live: summaries and quizzes stay "Not available yet" until an LLM provider is approved with the developer. Container files have not been built or run.

### Groq approval (2026-12-23)

**Scope:** The developer enabled Zero Data Retention, shared the free-plan limits and approved Groq. Changes:
- Catalogue: `groq` approved for LLM only; Whisper is not approved.
- Model: `openai/gpt-oss-120b` with `reasoning_effort: low`, and a generic user agent (Groq's firewall blocks the Python default).
- Guard quotas under the free limits. Learning Hub context cut to 6,000 characters.
- Disclosure shown before use.
- Deterministic answer-support check, added because the Hindi benchmark gave an answer from general knowledge.
- Tests never use the real key (conftest blanks it and blocks network calls); e2e passes a blank key too.

| Check | Result |
|---|---|
| Benchmark, 8 real calls (non-sensitive text) | See decision 0016: valid JSON in all three languages, 0.8–1.6 s; injection not obeyed; one ungrounded Hindi answer, now dropped by the support check |
| Test results | See the latest slice log entry |

---

### §9: Interview Studio (text: Phase 1; voice: Phase 2)
| Requirement | Status |
|---|---|
| Types (HR, technical, project, behavioural, mixed, custom); durations 5–45 min | Tested (custom limited to bank topics; free topics need an approved LLM) |
| Plan before start; adaptive follow-ups within backend-enforced limits | Tested (rule-based generic follow-ups, 0–2; bounded ±1 difficulty adaptation from key-point coverage) |
| Strict mode (no hints) by default; coaching separate | Tested (practice mode returns tips only when strict is off) |
| Server-authoritative state machine; idempotent events | Tested |
| Pause, resume and reload recovery; network failure never penalised | Tested (heartbeat loss → interrupted from last activity; reload → explicit resume) |
| Skips are unanswered, not wrong; irrelevant answer gets one retry | Tested (one neutral reminder for very short answers; true relevance check needs an LLM) |
| Versioned rubrics; separate correctness, reasoning, completeness, communication, delivery | Partial: `baseline-v1` measures key-point coverage + delivery only; correctness/reasoning/completeness shown as **not assessed** until an LLM evaluator is approved |
| Report with evidence, uncertainty, dispute and reassessment | Tested (original kept; reassessments stored separately) |
| Compare only same role/type/language, difficulty ±1, same rubric | Tested |
| Voice: consent, readiness check, STT confidence, correction, interruptible TTS, text fallback | Tested with a scripted recogniser (decision 0011, on-device only); real-device check pending |
| No raw audio retention; no accent, personality or psychological scoring | Tested: audio never leaves the browser; only text, mode and confidence are stored; low confidence adds a note and never lowers a score |
| Communication coaching and practice modes | Tested: 8 practice modes (read-aloud, concise, structured, spontaneous, summarise, project, HR, technical) with deterministic `comm-v1` metrics (length, fillers, sentence length, structure cues, read-aloud match, summary coverage, pace for voice). Grammar, vocabulary and relevance: **not assessed** until an LLM is approved. Pauses: not measured |

### §10: Learning Hub (Phase 3)
| Requirement | Status |
|---|---|
| Secure upload and ingestion pipeline with visible status | Tested (signature/structure checks reused from resumes; queued → indexing → ready/failed, retry) |
| Selected-document-only answers, clickable citations, abstention, conflicts | Tested in **passage mode**: cited source passages from selected documents only, open-in-context citations, abstention. Conflicts: passages from different documents are shown side by side with a note; automatic disagreement detection needs an LLM |
| Retrieval | Postgres full-text (`tsvector`, GIN). Vector retrieval (pgvector) waits for an approved embedding provider or local model (decision 0010) |
| Summaries, quizzes, history, weak topics | Search history: tested. Summaries, quizzes (count, difficulty, multiple-choice/true-false), quiz history and weak topics: **built, not live**. Tested with a fake approved provider (citation validation, flagged passages withheld from the model, hidden answers, deterministic scoring, isolation, deletion with the source document, bounded retries). **Live since 2026-12-23** with GroqCloud (decision 0016): provider disclosure before use, and each quiz answer or summary point must be stated in the passage it cites. Without a key it shows "Not available yet" |
| Prompt-injection defences; per-user isolation | Tested (instruction-like passages flagged and shown as plain content; no tools exist; owner filter on every query) |
| Full deletion propagation | Tested (file, chunks and their index entries, history references) |

### §11–13: Agents, providers, email
| Requirement | Ph | Status |
|---|---|---|
| Supervisor and 8 specialist graphs with typed contracts | 1–4 | Partial: supervisor + Learning/RAG graphs (typed state). The other specialists have no AI step yet and stay deterministic services (decision 0018) |
| Durable checkpoints with ownership, minimised content | 1 | Not used yet: both graphs finish in one request; resumable work is in Postgres (interview state machine, job queue). Revisit trigger in 0018 |
| Central quota controller, circuit breakers, bounded retries | 1 | Tested (guard; no AI provider approved yet, so nothing is called) |
| Observability (run ID, latency, provider, error category; redacted) | 1 | Tested: `provider_usage` per call and `agent_runs` per graph run (run id, nodes, status, latency, error category; no content) |
| LLM adapter (`app/providers/llm.py`): JSON-only output validated by Pydantic, no tools, every call through the guard; Groq transport (stdlib HTTP, generic user agent) | 3 | **Live** for Learning Hub only: Groq approved for LLM 2026-12-23 (decision 0016), `openai/gpt-oss-120b`, quotas 9/min, 90/day, 25/user/day. Benchmarked on non-sensitive EN/HI/Hinglish text. Tests never call the real API (blank key and a network block in conftest) |
| Optional BYOK, encrypted at rest | 5 | Tested: AES-256-GCM under `ULTRON_SECRETS_KEY`, owner-bound, write-only, reauth + consent, same provider policy, separate quota, ledgered deletion (`test_byok.py`, `e2e/test_app_byok.py`) |
| Email adapter; Mailpit locally; idempotent with bounded retries | 1 | Tested |

### §14: Code execution
| Requirement | Status | Evidence |
|---|---|---|
| Disabled by default; cannot be enabled by config | Tested | `test_code_execution_cannot_be_enabled` |

### §16: Security and privacy
See `docs/SECURITY.md` for the per-control status. Phase 0 baseline: Tested.
Ownership, auth and uploads: Tested (Phases 1–3, see SECURITY.md).

| Requirement | Status |
|---|---|
| Data export (ZIP, data dictionary, files, no secrets; reauth, 3/day, 72 h expiry) | Tested (API + e2e download) |
| Account deletion (password + DELETE; cascade; files; jobs; provider usage unlinked; email) | Tested (API + e2e) |
| Deletion ledger (DB + file, filed after commit, replay after restore, pruning) | Tested, including a real restore |
| User-visible deletion status ("backups clear by") | Tested (API); shown in Settings |
| Retention: interview/practice auto-delete, inactive accounts (notice then delete), log/token/export pruning, orphan files | Tested (API, maintenance runs) |
| Incident workflow, maintenance mode | Tested: service notices, maintenance pauses user changes (503), CLI to end sessions and resolve notices, runbook in SECURITY.md |

### §17: Admin Console (Phase 4)
| Requirement | Status |
|---|---|
| Separate area, server-side permissions, no public admin sign-up | Tested (`#/admin`, not in primary nav; 404 for non-admins, 403 per missing permission; grants via local CLI only) |
| Least-privilege permissions; reauth for sensitive actions | Tested (10 named permissions; restrict/provider/source changes need recent password) |
| Users: search, status, history, temporary restriction | Tested (metadata and counts only; restriction revokes sessions; admins/self excluded) |
| AI providers: status, quota metadata, errors, kill switch | Tested (registry + guard snapshot; runtime kill switch refuses calls, no fallback) |
| Job sources: permissions, health, pause/disable | Tested (pause/resume needs evidence; disable; approval stays a developer decision). No sources registered yet |
| Security events | Tested (list, filter) |
| System health | Tested (DB size, disk, storage, queue, failed jobs; memory/load on Linux only; backups "not configured") |
| Feedback and issues | Tested (user form in Settings with safe diagnostics; admin status and notes) |
| Tamper-evident, searchable audit | Tested (hash chain + DB trigger; integrity check in console and CLI) |
| Incident timeline, maintenance mode | Tested (System health → Service notices) |
| Usage forecasts | Not started (needs real provider usage) |

### §18: Infrastructure
| Requirement | Ph | Status |
|---|---|---|
| Lightweight local dev (only the DB container; memory-capped) | 0 | Tested (DB ~47 MiB) |
| Postgres-backed job queue | 1/3 | Tested (decision 0008; worker also queues daily maintenance) |
| Production hosting decision (OCI or alternative) | 5–6 | Decided 2026-12-29: Render free web service + Neon free PostgreSQL, Singapore (decision 0020). Built: database file storage (migration 0017), embedded worker, `app.ops.serve`, `render.yaml`. Rehearsed in Docker at 512 MB / 0.1 CPU (docs/OPERATIONS.md). Not deployed |
| Backups, restore drill, deletion ledger | 5 | Built and tested locally (encrypted bundles, verify, non-overwriting restore, drill 2026-12-17 ok). Not live: no host, no off-site destination, no schedule |
| Deployment automation and rollback | 5 | Partial: `Dockerfile` (app and backup targets), `compose.prod.yml`, `deploy/Caddyfile`. **Full stack rehearsed locally on 2026-12-24** (HTTPS, headers, internal-only database, read-only containers, sign-in, upload, worker, search, backup and restore drill ok in 67.7 s). Not deployed; rollback on a real host not tested |

### §19: PWA, offline and notifications (Phase 5)
| Requirement | Status |
|---|---|
| Manifest and icons (incl. maskable) | Tested |
| Service worker, offline shell, update handling | Tested (offline shell e2e; `/api/` never cached). Update prompt never shown on the live interview page: built, manual check pending |
| Notifications with category controls | Tested: in-app bell from own records, dismiss, categories, quiet hours. Browser notifications only while a tab is open (no push service): built, manual check pending |
| Install guidance | Built (Settings → Install app; browser prompt where offered, short per-platform guidance otherwise) |

### §21: Testing and quality gates
| Requirement | Status |
|---|---|
| Unit, API, DB and migration tests | Tested (foundation) |
| Frontend interaction and accessibility tests | Tested (public pages) |
| All other required regression scenarios (§21 list) | Not started; added per phase |

---

## Phase 0 exit criteria

| Criterion | State |
|---|---|
| Clean reproducible local setup | Met (README; run from scratch on this machine) |
| Baseline tests documented | Met (`docs/TESTING.md`) |
| No secrets committed | Met: scan clean; first commit awaits developer go-ahead |
| Windows setup documented | Met |
| Architecture approved | Met: developer approved 2026-12-16 (incl. decision 0006 landing copy) |

**Phase 0: complete (2026-12-16).**
