# 0015: PWA offline shell, notifications and service notices

- **Date:** 2026-12-17
- **Status:** Accepted for development. Device checks (install, update prompt, browser
  notifications on Android and Windows) are pending.
- **Relates to:** CLAUDE.md §16 (incidents), §17 (maintenance mode, incident timeline), §19.

## Decision

- **Service worker** (`/sw.js`, scope `/`): network first for the app's own static files, cache
  only as the offline fallback; `/api/` is never intercepted, so personal data is never cached
  and nothing needs clearing at sign-out. A new version waits until the user chooses "Update
  now"; the prompt is not shown on the live interview page.
- **Notifications** are computed on request from the user's own records (paused interviews,
  roadmap proposals and overdue tasks, resume suggestions, failed documents, new sign-ins in
  the last 14 days, open service notices). Only preferences and dismissed ids are stored.
- **Browser notifications** are opt-in (permission asked only when the user turns them on),
  use a detail-free `public_title`, respect categories and quiet hours, and only run while a tab
  is open. **No push service**: Web Push would send payload metadata through browser vendors'
  push services, which needs its own privacy review; not needed for V1.
- **Service notices** (`incidents`) are written by admins with `incidents.manage` (password
  confirmation, audited) and are public through `/api/v1/status`. A *whole service /
  maintenance* notice makes the API refuse changes from non-admins with `503 maintenance`.
- **Incident tooling:** CLI `revoke-sessions` and `resolve-notices`; runbook in SECURITY.md.

## Alternatives considered

- *Cache-first service worker:* faster, but users could run stale code against a newer API.
- *Stored notification rows:* would duplicate personal content and need their own retention.

## Revisit

If users need reminders when ULTRON is closed (would need Web Push and a privacy review).
