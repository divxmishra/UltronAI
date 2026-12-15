# Privacy and retention

These are product policy targets from CLAUDE.md §16. They need legal review before public launch
(§25 item 12). Nothing below is implemented in Phase 0 except the provider privacy gate.

## Data categories and default retention

| Category | Default | Notes |
|---|---|---|
| Raw interview audio | **Never stored** | Processed for transcription, then discarded. Provider behaviour must be verified (Phase 2). |
| Transcripts, sessions, reports | Until the user deletes them | Optional auto-delete setting |
| Resumes and profile facts | Until the user deletes them | Deleting a resume removes facts derived only from it |
| Learning documents | Until the user deletes them | Deletion covers text, chunks, embeddings, caches and artifacts |
| Inactive accounts | 24 months | Advance warnings and an export opportunity |
| Backups | 90 days | Encrypted before upload; a deletion ledger is re-applied after restore |
| Audit logs | 1 year | Content-minimised and tamper-evident |

## External providers
- Only providers whose terms forbid training on our inputs can pass the registry gate.
  `trains_on_inputs` must be `False`, not unknown.
- Before data leaves for a provider, the user sees which provider and where processing happens.
  Groq processes in the US, which needs a cross-border disclosure.
- No real user data is used for provider evaluation. Benchmarks use non-sensitive fixtures.

## Browser storage
- `localStorage` holds only the theme preference (`ultron.theme`).
- Authentication material is never stored in browser storage.

## Deletion honesty
The UI will show three distinct states: removed from the live system, purge from backup pending
(with a date), and complete.
