# 0007 — Email delivery

- **Date:** 2026-12-16
- **Status:** Accepted for development. Production provider not yet selected.

## Decision
- A single SMTP adapter (`app/providers/email_smtp.py`) is gated by the provider registry.
- **Development and tests:** the `smtp-local-capture` provider (Mailpit on `127.0.0.1:1025`, web
  UI at `:8025`). It is marked `production_allowed=False`, so the registry refuses it in
  production. Nothing reaches a real inbox.
- **Production:** no provider is approved. Until one is researched under CLAUDE.md §13 (free
  limits, sender/domain verification, deliverability, privacy terms, no payment method),
  verification and reset emails cannot be delivered in production. That blocks the release
  gate, not development.

## Design
- **Delivery ledger:** `email_deliveries` records idempotency key, template, status, attempts and
  error category only. **Message bodies and links are never stored**, because they contain
  one-time tokens.
- **Idempotency:** one ledger row per logical message (for example `verify:<token hash>`). A
  duplicate enqueue returns nothing to send.
- **Retries:** at most 3 attempts with 0/2/8 s backoff, and only for retryable categories
  (`smtp_unreachable`). Permanent failures (`recipient_refused`, `smtp_auth_failed`) and a
  provider being unavailable or killed are not retried.
- **Status honesty:** `sent` means the SMTP server accepted the message, not that it reached an
  inbox.
- **Delivery runs after the HTTP response** (FastAPI background task). It moves to the
  PostgreSQL job queue when that exists, so failed sends can be retried after a restart.

## Revisit
When the job queue lands, and before Phase 6 (production provider selection).
