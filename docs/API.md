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
