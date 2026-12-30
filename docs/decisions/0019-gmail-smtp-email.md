# 0019 — Production email through Gmail SMTP with an app password

- **Status:** Accepted by the developer 2026-12-24 (chosen over Brevo free)
- **Spec:** CLAUDE.md §13, §16

> **Update 2026-12-29 (decision 0020):** the app is now hosted on Render's free plan, which
> blocks outbound SMTP ports, so this route cannot be used there. It still applies to a VM
> deployment (`compose.prod.yml`). Correction: the original text said no code change was
> needed. In fact the SMTP adapter was tied to the development-only Mailpit entry, which the
> registry refuses in production. A `gmail-smtp` registry entry and the
> `ULTRON_EMAIL_PROVIDER=gmail-smtp` setting were added on 2026-12-29.

## Decision

Verification and password-reset emails go through `smtp.gmail.com:587` (STARTTLS), using
the SMTP adapter with `ULTRON_EMAIL_PROVIDER=gmail-smtp`.
- The account is a Google account the developer controls. A separate account just for ULTRON
  is recommended.
- It authenticates with a 16-character app password, which requires 2-Step Verification on
  that account.
- The app password is stored only in `.env.prod` on the server. It is never committed and
  never shared in chat.
- `ULTRON_EMAIL_FROM` must be that Gmail address, because Gmail replaces other From
  addresses.

## What is sent to Google

The recipient's email address and the message: a verification or reset link, or a short
notice. Nothing else. Sent mail stays in that account's "Sent" folder under Google's terms, so
the developer should not use a personal mailbox they share.

## Limits and evidence (checked 2026-12-24)

- Google documents the Workspace limit as 2,000 per day (500 for trial accounts), counted per
  rolling 24 hours: https://support.google.com/a/answer/166852
- For personal accounts, third-party documentation gives about 500 per day:
  https://developer.nylas.com/docs/cookbook/email/gmail-smtp-settings.md
- Going over the limit can suspend sending for a while.
- An app password is revoked automatically when the account password changes.
- Existing bounded retries and idempotency keep duplicates out.

## Alternatives

Brevo free (300 per day, with "Sent with Brevo" branding): https://help.brevo.com/hc/en-us/articles/208580669

## Revisit

- Before a public launch with more sign-ups than the daily limit.
- If the app moves to its own domain (then a provider with SPF/DKIM on that domain).
