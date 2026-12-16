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
| GET | `/api/v1/auth/google/start` | — | `503 feature_unavailable` until an OAuth client is configured |
| GET | `/api/v1/account/me` | session | Current user |
| PATCH | `/api/v1/account/me` | session + CSRF | `{display_name}` |
| GET | `/api/v1/account/sessions` | session | Active sessions (device summary, created and last-seen times, current flag) |
| DELETE | `/api/v1/account/sessions/{id}` | session + CSRF | Revoke one of **your** sessions (404 otherwise) |
| POST | `/api/v1/account/sessions/revoke-others` | session + CSRF | Sign out every other device |
| POST | `/api/v1/account/reauth` | session + CSRF | `{password}`. Unlocks sensitive actions for 10 min |
| POST | `/api/v1/account/password` | session + CSRF | `{current_password, new_password}`. Signs out other devices |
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
| GET / PUT / DELETE | `/api/v1/career/saved[/{job_id}]` | session (+CSRF) | Saved jobs; `{status: interested|applied|interviewing|rejected|offer}`, set manually |

**CSRF:** send `X-CSRF-Token` on every POST, PUT, PATCH and DELETE. Get the token from `/auth/csrf`
or from the login, verify or reset response. Rate-limited endpoints return `429 rate_limited`
with `details[0].retry_after_seconds`.
