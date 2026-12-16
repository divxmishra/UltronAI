# 0013: Admin Console, permissions and audit

- **Date:** 2026-12-17
- **Status:** Accepted for development.
- **Relates to:** CLAUDE.md §5 (no public admin sign-up), §16, §17, §21.

## Decision

- **Grants, not a role.** The `admin` role alone grants nothing. Each admin holds named
  permissions:
  - `users.read`, `users.restrict`
  - `providers.read`, `providers.manage`
  - `sources.read`, `sources.manage`
  - `security.read`, `system.read`, `support.manage`, `audit.read`
- **Granting.** Only the local CLI grants permissions:
  `python -m app.domains.admin.cli grant --email … --perm …`. The account must be verified,
  and no web route can create an admin.
- **Visibility.** Non-admins get `404` from every admin route, so the console isn't
  advertised. Admins without the right permission get `403`.
- **Sensitive actions** (restrict a user, provider kill switch, source state) need a password
  confirmation within the reauthentication window, and every change records a reason.
  - Admin accounts and the acting admin can't be restricted from the console.
  - Restricting an account revokes all of its sessions.
- **Audit log.** `admin_audit_events` is a hash chain: each row stores the previous row's
  hash and a SHA-256 over its own fields.
  - A Postgres trigger rejects every `UPDATE`, and any `DELETE` before 365 days (the CLAUDE.md
    §16 baseline).
  - The console and the CLI (`verify-audit`) recompute the chain, so tampering that bypasses
    the trigger is still detected.
  - Writers are serialised with an advisory lock.
- **No private content.**
  - User views show account metadata, counts and security event types only.
  - There is no impersonation.
  - Feedback carries only the message plus route, app version and request id. Nothing is
    attached automatically.
- **Provider kill switch.** `provider_controls` is checked by the provider guard before every
  call. A disabled provider is refused immediately, with no fallback to another provider.
- **Job sources.** Admins can pause, resume (only with recorded evidence) or disable a
  source. Approving or re-enabling a disabled source is a developer decision, so the console
  can't do it.
- **System health** is measured, not estimated:
  - database size, disk, stored files, queue states, failed jobs;
  - memory and load only where the OS exposes them (Linux), otherwise "not measured";
  - backups shown as "not configured" until Phase 5.

## Limitations

- Separation of duties depends on how grants are given. The CLI makes any split possible but
  doesn't enforce one.
- No incident timeline or maintenance mode yet (Phase 5).
- CPU and memory trends are not stored; only current values are shown.
