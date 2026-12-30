# Privacy and retention

Policy targets come from CLAUDE.md §16. The final policy needs legal review before public launch
(§25 item 12). Implementation: `backend/app/domains/privacy/` (decision 0014).

## Data categories and retention (implemented)

| Category | Default | User control | Enforced by |
|---|---|---|---|
| Raw interview audio | **Never stored** | — | Recognition runs on the device (decision 0011); the server never receives audio |
| Interview sessions, answers, reports | Until the user deletes them | Delete one; or auto-delete after 30/90/180/365 days (finished sessions only) | Daily maintenance |
| Speaking practice | Until the user deletes them | Delete one; or auto-delete after 30/90/180/365 days | Daily maintenance |
| Resumes and profile facts | Until the user deletes them | Deleting a resume removes facts derived only from it | Request time |
| Learning documents | Until the user deletes them | Deletion removes file, text, chunks, search index and history references | Request time |
| Data exports (ZIP) | 72 h (`ULTRON_EXPORT_TTL_HOURS`) | Request up to 3 a day | Daily maintenance |
| Inactive accounts | 24 months (`ULTRON_INACTIVE_ACCOUNT_MONTHS`) | Signing in cancels it | Email notice 30 days before; deletion only after the notice period. Admin accounts are never auto-deleted |
| Security events, admin audit log | 1 year (`ULTRON_AUDIT_RETENTION_DAYS`, min 365) | — | Daily maintenance; the audit chain check anchors on the oldest remaining row |
| Email delivery records, provider usage | 90 days | — | Daily maintenance (no addresses or content are stored in either) |
| Expired sign-in links, sessions, rate-limit counters | Days after expiry | — | Daily maintenance |
| Backups | 90 days (`ULTRON_BACKUP_RETENTION_DAYS`) | — | Backup tooling (see BACKUP_RESTORE.md) |
| Deletion ledger | Until every backup that could hold the data has expired | Users see counts and the "backups clear by" date | Daily maintenance prunes it |

Daily maintenance is queued by the worker once per UTC day (`privacy.maintenance`). It can also
be run by hand: `python -m app.domains.privacy.cli maintenance`. Stored files that no record
points to (for example after a crash between a commit and the file delete) are removed after a
one-day grace period.

## Export

Settings → Data and privacy → **Export my data** (needs a recent password check). A background
job builds one ZIP:

- `README.txt` and `data_dictionary.json` (every table and column included, with types);
- one JSON file per area: account, profile (with history and provenance), resumes, career,
  roadmaps, interviews, practice, learning, support;
- `files/`: the original resumes and learning documents.

Left out on purpose: password hashes, session and one-time tokens, storage keys, embeddings and
search vectors (derived from the included documents), anonymised network data, provider usage
and anything belonging to another user. Downloads are `Cache-Control: private, no-store`.

## Account deletion

Settings → Data and privacy → **Delete my account…** asks for the password and the word DELETE.
Then, in order:

1. a ledger entry is committed (identifiers only);
2. every row owned by the user is removed (`ON DELETE CASCADE` from `users`); queued jobs are
   deleted; provider-usage rows lose the user id; security events keep no link to the person;
3. stored files are deleted (anything missed is caught by the orphan sweep);
4. the entry is appended to the ledger file, the session cookies are cleared, and a confirmation
   email is sent (its delivery record keeps no address and no user link).

## Deletion honesty

The UI distinguishes:

- **Deleted from ULTRON**: gone from the live system immediately.
- **Copies inside encrypted backups**: expire by a shown date (request time + backup retention).
- If a backup is restored, the deletion ledger is applied again before the service resumes
  (see BACKUP_RESTORE.md), so a restore cannot bring deleted data back.

We do not claim complete erasure while a retained backup may still hold a copy.

## External providers
- Only providers whose terms forbid training on our inputs can pass the registry gate.
  `trains_on_inputs` must be `False`, not unknown.
- Before data leaves for a provider, the user sees which provider and where processing happens.
- **GroqCloud (approved 2026-12-23, decision 0016), text only.**
  - What is sent: only passages from the documents the user selects, when they ask for a
    summary or quiz. Passages flagged as instruction-like are never sent.
  - What is not sent: profile, resume, interviews, audio, email or account identifiers.
  - Where: United States. The Learning Hub shows this disclosure next to the button,
    before anything is sent.
  - Retention: organisation-wide Zero Data Retention is on (inputs and outputs are not logged).
  - Recorded locally: one usage row per call (feature, outcome, latency). No content.
  - Still open: legal review of the India → US transfer, part of the release gate.
- **Hosting (decision 0020).** The app runs on Render (web service, Singapore) and the
  database on Neon (PostgreSQL, AWS Singapore). Together they hold all account data,
  including uploaded files, which are stored in the database. Both are processors under their
  own terms. Render's disk is temporary, so nothing is kept outside the database.
- **Email.**
  - On Render (decision 0020) email would go through Brevo's HTTPS API: the recipient
    address and the message (a link or short notice) only, hosted in the EU. **Not approved
    yet.** Until it is, no email is sent from the hosted app.
  - On a VM (decision 0019) Gmail SMTP from ULTRON's own Gmail account is approved. Copies
    stay in that account's Sent folder under Google's terms.
- **Google sign-in (decision 0017).** Only when the user chooses it. We ask Google for
  `openid email profile` and keep the Google account id, the email and the display name.
  Nothing from ULTRON is sent to Google beyond the sign-in request. Google's own privacy
  terms apply on Google's pages.
- **Own AI key (BYOK, decision 0018).** Optional. When a user saves their own GroqCloud key,
  the same passages described above go to GroqCloud on *their* account. The user ticks a
  consent box naming the provider and the features first. The key is encrypted
  (AES-256-GCM), never shown again or logged, and deleted (with a deletion-ledger entry) when
  they remove it or their account. Exports never include it.
- **Search** reads only the user's own records and the public role catalogue, and returns
  titles and labels only. Nothing is sent to any provider.
- No real user data is used for provider evaluation. Benchmarks use non-sensitive fixtures.

## Browser storage
- `localStorage`: theme (`ultron.theme`) and dismissed tips (`ultron.tip.*`). Nothing personal.
- `sessionStorage`: the chosen onboarding path (cleared on sign-out) and the ids of notices
  already shown as browser notifications (`ultron.notified`, no content).
- Service worker cache (`ultron-shell-*`): only the app's own HTML, CSS, JS, icons and
  manifest. Nothing under `/api/` is ever cached, so no personal data is stored offline.
- Browser notifications are opt-in and use detail-free text (no names, answers or file names).
- Authentication material is never stored in browser storage. Exports are downloaded through a
  short-lived in-memory object URL that is revoked after the download starts.
