# API

- Base path: `/api/v1`. The interactive OpenAPI docs are at `/api/docs` outside production, and
  the schema at `/api/openapi.json`.
- All JSON. Each phase's endpoints are added here as they are implemented.

## Conventions
- **Errors:** `{"error": {"code": str, "message": str, "request_id": str, "details"?: [...]}}`.
  Codes include `not_found`, `validation_error`, `unauthenticated`, `forbidden`, `rate_limited`,
  `service_unavailable` and `internal_error`.
- **Correlation:** every response carries `X-Request-ID`. Clients may send a safe value
  (`[A-Za-z0-9-]{8,64}`) and otherwise the server generates one.
- **Unknown `/api/*` paths** return a JSON 404. They never fall through to HTML.
- **Planned (Phase 1+):**
  - cursor pagination with bounded page size,
  - `Idempotency-Key` header on retryable writes,
  - CSRF header on cookie-authenticated state changes,
  - UUID identifiers.

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/v1/health/live` | none | Process is up: `{"status":"ok"}` |
| GET | `/api/v1/health/ready` | none | DB and pgvector reachable. 200 `{"status":"ok","checks":{...}}`, otherwise 503 with booleans only |
| GET | `/api/v1/auth/csrf` | none | Issue or return the CSRF token: `{csrf_token, authenticated}` |
| POST | `/api/v1/auth/register` | CSRF | `{email, password, display_name?}`. Always `202` with the same message (no enumeration) |
| POST | `/api/v1/auth/verify-email` | CSRF | `{token}`. Verifies, applies the sign-up password, signs in: `{user, csrf_token}` |
| POST | `/api/v1/auth/resend-verification` | CSRF | `{email}`. Always `202` |
| POST | `/api/v1/auth/login` | CSRF | `{email, password}`. Returns `{user, csrf_token}`; `401 invalid_credentials` is identical for unknown email and wrong password |
| POST | `/api/v1/auth/logout` | CSRF | Revokes the current session and clears cookies |
| POST | `/api/v1/auth/password/forgot` | CSRF | `{email}`. Always `202` |
| POST | `/api/v1/auth/password/reset` | CSRF | `{token, password}`. Revokes all sessions, then signs in |
| GET | `/api/v1/auth/providers` | — | `{google: bool}`: whether Google sign-in is configured |
| GET | `/api/v1/auth/google/start` | — (`mode=reauth` needs a session) | `?mode=signin\|reauth&next=/path` → 303 to Google with PKCE, state and nonce; sets a 10-minute signed flow cookie. Not configured → 303 `/app/#/login?google=unavailable` |
| GET | `/api/v1/auth/google/callback` | flow cookie | Exchanges the code, validates the ID token, signs in, links or creates the account (or confirms a reauth), then 303 to `/app/#{next}`. Errors → `/app/#/login?google=<reason>` (reauth: `/app/#{next}?reauth=failed`) |
| GET | `/api/v1/account/me` | session | Current user |
| PATCH | `/api/v1/account/me` | session + CSRF | `{display_name}` |
| GET | `/api/v1/account/sessions` | session | Active sessions (device summary, created and last-seen times, current flag) |
| DELETE | `/api/v1/account/sessions/{id}` | session + CSRF | Revoke one of **your** sessions (404 otherwise) |
| POST | `/api/v1/account/sessions/revoke-others` | session + CSRF | Sign out every other device |
| POST | `/api/v1/account/reauth` | session + CSRF | `{password}`. Unlocks sensitive actions for 10 min |
| POST | `/api/v1/account/password` | session + CSRF | `{current_password, new_password}`. Signs out other devices |
| GET | `/api/v1/account/data` | session | Retention choices, last 10 exports, own deletion counts and "backups clear by" date, policy numbers |
| PUT | `/api/v1/account/retention` | session + CSRF | `{interviews_days, practice_days}`: `null` (keep) or 30/90/180/365 |
| POST | `/api/v1/account/exports` | session + CSRF + reauth | `202` export request (returns the pending one if any). 3 per day (`429`) |
| GET | `/api/v1/account/exports/{id}/download` | session + reauth | ZIP (`private, no-store`). `404` for others' exports, `409 not_ready` if pending/expired |
| POST | `/api/v1/account/delete` | session + CSRF | `{password, confirm: "DELETE"}`. Deletes the account now, clears cookies; `401` wrong password, `422` missing confirmation |
| GET / PATCH | `/api/v1/profile` | session (+CSRF) | Profile, preferences, counts, `pending_review`, `missing` |
| POST | `/api/v1/profile/confirm` | session + CSRF | Confirm the profile (version +1) |
| GET | `/api/v1/profile/{kind}?state=` | session | `kind` = education, skills, experience, projects, certifications; `state` = proposed/confirmed/rejected (default: not rejected) |
| POST | `/api/v1/profile/{kind}` | session + CSRF | Manual entry → confirmed, `declared`. `409 duplicate` for an existing skill |
| PATCH / DELETE | `/api/v1/profile/{kind}/{id}` | session + CSRF | Edit (re-validated as a whole) / remove. 404 if not yours |
| POST | `/api/v1/profile/{kind}/{id}/decision` | session + CSRF | `{decision: confirm|reject, edits?}` for a proposal. A conflicting proposal replaces the confirmed value only on confirm |
| GET | `/api/v1/profile/{kind}/{id}/history` | session | Before/after events (owner only) |
| GET / POST | `/api/v1/goals` | session (+CSRF) | List / add `{target_role, notes?, make_primary?}`. First goal is primary |
| PATCH / DELETE | `/api/v1/goals/{id}` | session + CSRF | Edit / remove (no automatic primary promotion) |
| POST | `/api/v1/goals/{id}/primary` | session + CSRF | Explicitly change the primary goal |
| GET / POST | `/api/v1/resumes` | session (+CSRF) | List with versions / multipart upload `file`, `title?`, `resume_id?` → `202` version (`uploaded`) |
| GET | `/api/v1/resumes/versions/{id}` | session | Status: uploaded, processing, review, done, failed (`error_code`, `error_message`) |
| POST | `/api/v1/resumes/versions/{id}/retry` | session + CSRF | Requeue a failed extraction |
| GET | `/api/v1/resumes/versions/{id}/file` | session | Download your own original (attachment, no-store) |
| PATCH / DELETE | `/api/v1/resumes/{id}` | session + CSRF | Rename / delete (returns `{facts_removed, facts_kept}`) |
| GET | `/api/v1/career/overview` | session | Fit for active goals, evidence-based suggestions, catalogue version + review state, weights |
| GET | `/api/v1/career/roles` | session | Catalogue roles |
| GET | `/api/v1/career/roles/{slug}/fit` | session | Full deterministic breakdown + score history |
| GET | `/api/v1/career/jobs?min_score=&limit=` | session | Eligible listings from **approved** sources only; honest message when none |
| POST | `/api/v1/career/jobs/{id}/feedback` | session + CSRF | `{kind: relevant|not_relevant|hide_company|hide_role}` |
| GET | `/api/v1/interviews/options` | session | Goals, roles, types, durations, languages, bank topics; `voice_available: false` |
| GET / POST | `/api/v1/interviews` | session (+CSRF) | History / plan a session `{goal_id | role_title, kind, difficulty 1-3, duration_minutes 5|10|15|30|45, language en|hi|hinglish, mode: text|voice, strict, max_followups 0-2, topics[]}` → `201` in state `planned` |
| GET | `/api/v1/interviews/active` | session | Most recent open session for the resume banner, or `null` |
| GET / DELETE | `/api/v1/interviews/{id}` | session (+CSRF) | Live view (current question, draft, time budget) / delete session, answers and reports |
| POST | `/api/v1/interviews/{id}/events` | session + CSRF | `{client_event_id, type: start|pause|resume|interrupt|answer|skip|end|abandon, question_index?, text?, confirm?, input_mode?: text|voice, stt_confidence?: 0–1}`. For `answer`, `input_mode` and `stt_confidence` describe how the text was produced (confidence is kept only for voice; out of range → `422`). No audio is ever sent. Idempotent per `client_event_id`; duplicates return `outcome.duplicate`. `409 invalid_transition / not_active / stale / confirm_required` |
| POST | `/api/v1/interviews/{id}/heartbeat` | session + CSRF | Keeps an active session active; no heartbeat for 60 s → `interrupted` (clock stopped) |
| PUT | `/api/v1/interviews/{id}/draft` | session + CSRF | `{question_index, text}` autosave; allowed while paused |
| GET | `/api/v1/interviews/{id}/report` | session | Original report, separate reassessments, disputes, comparable earlier sessions |
| POST | `/api/v1/interviews/{id}/report/disputes` | session + CSRF | `{turn_index, note}` |
| POST | `/api/v1/interviews/{id}/report/reassess` | session + CSRF | Re-run the evaluator; stored separately, original unchanged |
| GET / POST | `/api/v1/learning/documents` | session (+CSRF) | Library / multipart upload `file`, `title?` → `202` (`uploaded`) |
| GET / PATCH / DELETE | `/api/v1/learning/documents/{id}` | session (+CSRF) | Status / rename `{title}` / delete (returns `{chunks_removed, history_entries_updated}`) |
| POST | `/api/v1/learning/documents/{id}/retry` | session + CSRF | Requeue a failed ingestion |
| GET | `/api/v1/learning/documents/{id}/file` | session | Download your original (attachment, no-store) |
| GET | `/api/v1/learning/documents/{id}/passages/{ordinal}?context=0-3` | session | Cited passage with neighbouring passages |
| POST | `/api/v1/learning/search` | session + CSRF | `{question, document_ids[1-10]}` → `{abstained, reason?, passages[{document_title, location, page, section, snippet, suspicious}], multiple_sources}`; `409 not_ready` |
| GET / DELETE | `/api/v1/learning/history` | session (+CSRF) | Search history / clear it |
| GET | `/api/v1/learning/ai` | session | `{available, note}`: whether an approved AI provider can serve summaries and quizzes |
| POST | `/api/v1/learning/summaries` | session + CSRF | `{document_ids[1-10], length: concise\|detailed}` → `{points[{text, citations[]}], abstained, reason}`; `503 ai_unavailable` without an approved provider; not stored |
| GET / POST | `/api/v1/learning/quizzes` | session (+CSRF) | List / create `{document_ids, count 3-10, difficulty easy\|medium\|hard, question_type multiple_choice\|true_false}`; `201`, answers hidden; `422 insufficient_content`; `503 ai_unavailable` |
| GET / DELETE | `/api/v1/learning/quizzes/{id}` | session (+CSRF) | One quiz (answers hidden) / delete it and its attempts (deletion ledger) |
| POST | `/api/v1/learning/quizzes/{id}/attempts` | session + CSRF | `{answers: [index\|null]}` → score (skipped ≠ wrong), revealed answers with citations |
| GET | `/api/v1/learning/weak-topics` | session | Topics under 60 % over ≥2 answered questions in the last 30 attempts; topics are the cited document sections |
| GET | `/api/v1/coaching/modes` | session | Practice modes and prompts (`prompts-v1`, draft). Checking key points are not sent |
| GET / POST | `/api/v1/coaching/attempts[?mode=]` | session (+CSRF) | Last 50 attempts / `{mode, prompt_id, text ≤5000, input_mode text|voice, stt_confidence? 0–1, duration_seconds? ≤900}` → `201` with `comm-v1` metrics and tips. Voice-only fields are dropped for text. No audio field exists |
| DELETE | `/api/v1/coaching/attempts/{id}` | session + CSRF | Delete one attempt (owner only) |
| GET / POST | `/api/v1/roadmaps` | session (+CSRF) | Goals with roadmap summary / `{goal_id, hours_per_week 1–60}` → `201` with version 1 **proposed**. `409 exists / no_catalogue_role / goal_inactive` |
| GET / PATCH / DELETE | `/api/v1/roadmaps/{id}` | session (+CSRF) | Detail (accepted tasks with status and due dates, pending proposal with diff, `update_available`, skills: learning vs in profile) / `{hours_per_week?, reschedule_from_today?}` / delete |
| POST | `/api/v1/roadmaps/{id}/proposals` | session + CSRF | Propose an update from the current profile. `409 no_change` |
| POST | `/api/v1/roadmaps/{id}/versions/{n}/decision` | session + CSRF | `{decision: accept|reject}`. `409 already_decided` |
| PUT | `/api/v1/roadmaps/tasks/{task_key}/progress` | session + CSRF | `{status: not_started|in_progress|done|skipped, evidence_note?}`. Only keys in your roadmaps |
| GET | `/api/v1/progress` | session | Roadmaps, interviews (grouped like-for-like), practice per mode, Learning Hub counts. Stored records only |
| GET / POST | `/api/v1/feedback` | session (+CSRF) | Own feedback / `{category: bug|idea|content|account|other, message 5–2000, route?, app_version?, request_id?}`. 10 per day |
| GET | `/api/v1/admin/me` | admin | Your permissions. **All `/admin/*` routes:** `404` for non-admins, `403 forbidden` without the permission, `403 reauth_required` for sensitive changes without a recent `/account/reauth` |
| GET | `/api/v1/admin/overview` | any admin | Counts: users, queue, providers, sources, open feedback |
| GET | `/api/v1/admin/users[?q=&status=&page=]`, `/admin/users/{id}` | `users.read` | Account metadata, counts, security event types, admin actions. No private content |
| POST | `/api/v1/admin/users/{id}/restrict` / `unrestrict` | `users.restrict` + reauth | `{reason}`. Revokes sessions. `409` for admins/self |
| GET / POST | `/api/v1/admin/providers[/{id}]` | `providers.read` / `providers.manage` + reauth | Status snapshot / `{disabled, reason}` kill switch |
| GET / POST | `/api/v1/admin/sources[/{id}]` | `sources.read` / `sources.manage` + reauth | Registry / `{action: pause|resume|disable, reason}` |
| GET | `/api/v1/admin/security[?type=&page=]` | `security.read` | Security events |
| GET | `/api/v1/admin/system` | `system.read` | Measured health: DB, disk, storage, queue, failed jobs, memory/load where available |
| GET / PATCH | `/api/v1/admin/feedback[/{id}]` | `support.manage` | Issues with safe diagnostics / `{status, admin_note?}` |
| GET | `/api/v1/admin/audit[?action=&target_id=&page=]` | `audit.read` | Events + chain integrity result |
| GET / POST / PATCH | `/api/v1/admin/incidents[/{id}]` | `system.read` / `incidents.manage` + reauth | Service notices / `{feature, status: degraded|unavailable|maintenance, message}` / `{status?, message?, action: update|resolve}` |
| GET | `/api/v1/status` | none | Open service notices and whether maintenance is on. No personal data |
| GET | `/api/v1/notifications` | session | Notices computed from your own records (`title`, detail-free `public_title`, `link`, `category`) + preferences |
| POST | `/api/v1/notifications/dismiss` | session + CSRF | `{ids: [...]}` (max 50) |
| PUT | `/api/v1/notifications/preferences` | session + CSRF | `{categories: {recovery|roadmap|profile|learning|security|system: bool}, browser, quiet_hours: {start, end} | null}` |

| GET | `/api/v1/search?q=&scope=` | session | Own records + public role catalogue. `scope`: `all|career|interview|learning|progress|profile`. `q` 2–80 chars; 5 per kind, 25 total; `{results: [{kind, title, detail, href}], truncated}` |
| GET | `/api/v1/account/provider-keys` | session | Own AI keys: `{available, providers: [{provider_id, features, has_key, added_at, last_used_at}]}`. Never the key |
| PUT / DELETE | `/api/v1/account/provider-keys/{groq}` | session + CSRF + recent reauth | `{api_key, consent: true}` / remove. `503 byok_unavailable` when the server has no `ULTRON_SECRETS_KEY` |

**Maintenance:** while a *whole service / maintenance* notice is open, every POST/PUT/PATCH/DELETE answers `503 maintenance` except sign-in/out, `/account/reauth` and admin routes; admins are not blocked.
| GET / PUT / DELETE | `/api/v1/career/saved[/{job_id}]` | session (+CSRF) | Saved jobs; `{status: interested|applied|interviewing|rejected|offer}`, set manually |

**CSRF:** send `X-CSRF-Token` on every POST, PUT, PATCH and DELETE. Get the token from `/auth/csrf`
or from the login, verify or reset response. Rate-limited endpoints return `429 rate_limited`
with `details[0].retry_after_seconds`.
