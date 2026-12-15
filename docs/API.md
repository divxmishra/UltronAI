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

**CSRF:** send `X-CSRF-Token` on every POST, PUT, PATCH and DELETE. Get the token from `/auth/csrf`
or from the login, verify or reset response. Rate-limited endpoints return `429 rate_limited`
with `details[0].retry_after_seconds`.
