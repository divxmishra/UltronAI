# Security

Security baseline per CLAUDE.md §16. "Implemented" means the control is in code and covered by a
test. Everything else is a plan.

## Implemented (Phase 0)

| Control | Where | Test |
|---|---|---|
| Strict CSP: no inline or eval script, no third-party origins, `frame-ancestors 'none'` | `core/middleware.py` | `test_csp_forbids_inline_and_third_party_scripts` |
| nosniff, Referrer-Policy, X-Frame-Options, COOP, CORP, Permissions-Policy (mic self-only) | `core/middleware.py` | `test_security_headers_on_every_response` |
| HSTS in production only | `core/middleware.py` | asserted absent outside production |
| Host header allow-list | `HostCheckMiddleware` (Starlette trusted-host). Only `/api/v1/health/live` is exempt, for platform health probes; it returns `{"status":"ok"}` only | `test_untrusted_host_rejected`, `test_liveness_answers_any_host_but_other_paths_do_not` |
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
| **Phase 1:** argon2id passwords (RFC 9106 profile), rehash on login | `auth/security.py` | `test_no_secrets_stored_in_plaintext` |
| Password policy: length 10–128, common-password and email checks, no composition rules | `auth/security.py` | `test_weak_password_rejected_without_echo` |
| Server-side sessions: only SHA-256 token hashes stored; absolute 30 d, idle 7 d expiry | `auth/service.py` | `test_expired_and_idle_sessions_rejected` |
| Cookies HttpOnly, SameSite=Lax, path=/; Secure plus `__Host-` prefix in production | `auth/deps.py` | `test_session_cookie_flags`, `test_production_uses_secure_host_prefixed_cookies` |
| CSRF on all state-changing `/api/v1` routes, bound to the session after login | `auth/deps.py` | `test_state_change_requires_csrf`, `test_pre_login_csrf_token_invalid_after_login` |
| No account enumeration (register, login, resend, forgot); argon2 runs even for unknown emails | `auth/service.py` | `test_register_existing_account_is_indistinguishable`, `test_login_failures_are_identical` |
| Account pre-hijacking blocked: sign-up password bound to the latest verification token | `auth/service.py` | `test_account_pre_hijacking_prevented` |
| Single-use, expiring verify (24 h) and reset (1 h) tokens, hash-only, sent in the URL fragment | `auth/service.py` | `test_verification_link_is_single_use`, `test_password_reset_flow` |
| Reset and password change revoke other sessions | `auth/service.py` | `test_password_reset_flow`, `test_change_password_requires_current_and_revokes_others` |
| DB-backed rate limits per anonymised IP and account (counted even when the request fails) | `auth/rate_limit.py` | `test_login_rate_limited_per_account` |
| Reauthentication window (10 min) for sensitive actions | `auth/deps.py` | `test_reauthentication` |
| Session ownership: you can only list or revoke your own | `auth/router.py` | `test_sessions_list_and_cross_user_revocation_blocked` |
| Temporary account restriction blocks existing and new sessions | `auth/deps.py` | `test_restricted_account_cannot_sign_in` |
| Security events with anonymised metadata (no raw IPs, emails or secrets) | `auth/service.py` | `test_no_secrets_stored_in_plaintext` |
| Google sign-in: PKCE S256, state and nonce in a signed 10-minute HttpOnly cookie, ID token claims validated (issuer, audience, expiry, nonce, verified email), open redirects blocked | `auth/google.py`, `auth/router.py` | `test_google_auth.py` |
| Unverified account with the same email secured before linking (password and sessions removed) | `auth/service.py` `google_sign_in` | `test_unverified_squatter_account_is_secured` |
| Google-only accounts confirm sensitive actions with the linked Google account | `auth/service.py` `google_reauthenticate` | `test_google_reauth_unlocks_account_deletion` |
| Own AI keys (BYOK): AES-256-GCM under a separate server secret, bound to user + provider, write-only, reauth + consent, same approval and kill switches, separate quota, wrong key can't trip the platform circuit, ledgered deletion | `providers/byok.py`, `domains/byok/router.py` | `test_byok.py` |
| Search filters on the signed-in user; `%`/`_` escaped; bounded | `domains/search/service.py` | `test_search.py` |
| Agent graphs: allow-listed tasks only, step limit, LangSmith tracing forced off, redacted run records | `agents/` | `test_agents.py` |

## Planned (by phase)
- **Phase 1 (remaining):**
  - Ownership checks on every new object type, with cross-user regression tests.
  - Upload signature validation and size limits.
  - Trusted-proxy client IP once a reverse proxy exists.
- **Phase 2:** WebSocket authentication and authorisation, an event schema with idempotency keys.
- **Phase 3:**
  - Document sandboxing: no macros or active content, decompression limits.
  - Prompt-injection isolation.
  - Per-user retrieval filter enforced in SQL.
- **Phase 4 (done, decision 0013):** permission-based admin access (CLI grants only),
  reauthentication for sensitive actions, hash-chained audit log with an append-only trigger,
  provider kill switch, no private content in the console.
- **Phase 5 (in progress):** data rights and encrypted backups (decision 0014); incident
  runbook and maintenance mode (below); secret scanning in CI. Still open: container scanning
  of the application image (built and rehearsed locally 2026-12-24, not yet scanned), Postgres
  row-level security as defence in depth.

## Incident runbook (CLAUDE.md §16)

Commands run from `backend` on the server. Every step below is written to the admin audit log.

1. **Classify.** Sev 1: data exposure or account takeover. Sev 2: a feature down or a provider
   misbehaving. Sev 3: degraded or cosmetic.
2. **Tell users.** Admin console → System health → Service notices: post a notice for the
   affected area. For Sev 1, or to stop all changes, post *Whole service / Maintenance*: users
   can still sign in and read, but every change is refused with `503 maintenance` until it is
   resolved. Admins keep working.
3. **Contain.**
   - Provider compromised or misbehaving: Admin console → AI providers → Disable (kill switch;
     no automatic fallback to another provider). Or set `ULTRON_PROVIDER_KILL_SWITCH` and restart.
   - Job source: Admin console → Job sources → Pause or Disable.
   - Accounts: restrict the account (console), or end sessions:
     `python -m app.domains.admin.cli revoke-sessions --email … --reason "…"`,
     or for everyone: `… revoke-sessions --all-users --reason "…"`.
   - Credentials: rotate `ULTRON_SECRET_KEY` (signs everyone out), SMTP and provider keys in
     `.env`; never paste them anywhere else.
4. **Preserve evidence.** Copy the admin audit log (`… admin.cli verify-audit` must say ok),
   the security events (Admin console → Security) and the server logs before changing more.
   Take a backup (`python -m app.ops.backup create`).
5. **Recover.** Fix, then restore from a backup if data was damaged (docs/BACKUP_RESTORE.md; the
   deletion ledger is re-applied automatically).
6. **End the notice.** Resolve it in the console, or `python -m app.domains.admin.cli
   resolve-notices` if the console is unreachable.
7. **Notify** affected users where required (legal review pending, CLAUDE.md §25 item 12) and
   write a short post-incident review: timeline, cause, what changes.

Suspicious accounts get temporary restrictions only; nothing deletes an account automatically
because of a suspicion score.

## Reporting
There is no public deployment yet. Report security issues privately to the developer.
