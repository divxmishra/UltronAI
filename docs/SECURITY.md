# Security

Security baseline per CLAUDE.md §16. "Implemented" means the control is in code and covered by a
test. Everything else is a plan.

## Implemented (Phase 0)

| Control | Where | Test |
|---|---|---|
| Strict CSP: no inline or eval script, no third-party origins, `frame-ancestors 'none'` | `core/middleware.py` | `test_csp_forbids_inline_and_third_party_scripts` |
| nosniff, Referrer-Policy, X-Frame-Options, COOP, CORP, Permissions-Policy (mic self-only) | `core/middleware.py` | `test_security_headers_on_every_response` |
| HSTS in production only | `core/middleware.py` | asserted absent outside production |
| Host header allow-list | `TrustedHostMiddleware` | `test_untrusted_host_rejected` |
| Safe error envelope: no stack traces, SQL or secrets | `core/errors.py` | `test_unhandled_error_is_generic` |
| Validation errors never echo submitted values | `core/errors.py` | Phase 1 tests with real forms |
| Readiness probe never leaks connection strings or driver errors | `api/v1/health.py` | `test_ready_reports_unavailable_without_leaking` |
| Request IDs sanitised (regex) before echoing | `core/middleware.py` | `test_unsafe_request_id_is_replaced` |
| Access log omits query strings, bodies, headers and cookies | `core/middleware.py` | by construction |
| Secrets typed `SecretStr` and hidden from repr/logs | `core/config.py` | `test_secrets_are_not_revealed_in_repr` |
| Production refuses placeholder or short secret keys and wildcard hosts | `core/config.py` | `test_production_rejects_*` |
| Static path traversal blocked | Starlette `StaticFiles` | `test_static_path_traversal_blocked` |
| Code execution cannot be enabled by config | `Settings.code_execution_enabled` | `test_code_execution_cannot_be_enabled` |
| Provider gate: no paid, trial, unapproved, possibly-training or killed provider | `providers/registry.py` | `test_provider_registry.py` |
| DB bound to loopback; dev credentials generated, `.env` git-ignored | `compose.dev.yml`, `.gitignore` | manual check |
| OpenAPI and docs disabled in production | `main.py` | Phase 5 production-config test |

## Planned (by phase)
- **Phase 1:**
  - argon2id password hashing.
  - Server-side sessions (HttpOnly, Secure, SameSite cookies) and CSRF double-submit.
  - Rate limiting and anti-enumeration responses.
  - Email verification and single-use expiring reset tokens.
  - Ownership checks on every object, with cross-user regression tests.
  - Upload signature validation and size limits.
- **Phase 2:** WebSocket authentication and authorisation, an event schema with idempotency keys.
- **Phase 3:**
  - Document sandboxing: no macros or active content, decompression limits.
  - Prompt-injection isolation.
  - Per-user retrieval filter enforced in SQL.
- **Phase 4:** Admin role-based access, reauthentication for sensitive actions, tamper-evident
  audit log.
- **Phase 5:** dependency, container and secret scanning in CI, incident runbook, Postgres
  row-level security as defence in depth.

## Reporting
There is no public deployment yet. Report security issues privately to the developer.
