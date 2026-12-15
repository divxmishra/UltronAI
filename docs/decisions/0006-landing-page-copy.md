# 0006 — Landing page: spec adjustments for accuracy

- **Date:** 2026-12-15
- **Status:** Accepted (developer approved 2026-12-16)

The developer's landing-page specification was implemented as written, except for the lines below.
Each one conflicted with CLAUDE.md honesty, audience or privacy rules (§1, §5, §16), and
CLAUDE.md takes precedence on engineering constraints.

| Spec text | Implemented | Reason |
|---|---|---|
| "check fresher role fit"; "fresher roles"; "Choose your fresher or entry-level target role" | "check role fit"; "target roles"; "Choose the role you want, at any experience level." | CLAUDE.md §1: open to all experience levels, no gate |
| Badge "Free for Students" | "Free to use" | Product is free for everyone. The original implied others pay. |
| Badge "English & Hinglish" | "English, Hindi & Hinglish" | CLAUDE.md supports all three |
| Badge "Zero Audio Storage" | "Raw audio never stored" | Precise: transcripts are stored under a separate retention policy |
| "Raw interview audio is discarded immediately after transcription." | "Interview audio is used only for transcription. ULTRON never stores it." | "Immediately" depends on the external speech-to-text provider's processing, which is not yet verified (§9). We can only guarantee ULTRON's own behaviour. |
| "never train public models" | "never used to train AI models" | Stricter and matches the registry rule (`trains_on_inputs` must be False) |
| "Export or permanently delete your data anytime in one click." | "Export or delete your data anytime from Settings." | Deletion requires reauthentication (§5), and encrypted backups keep data up to 90 days before purge (§16). "Permanently … in one click" would be inaccurate. |
| "verified growth across every practice session" | "trends across comparable sessions" | §9: only comparable sessions may be compared. "Verified" overstates it. |
| Pillar "Learning Hub (RAG)" | "Learning Hub" | Plain language: avoid jargon on first contact |

## Claims that must be re-verified at the release gate (Phase 6)
- "English, Hindi & Hinglish": requires passing provider benchmarks (decision 0005).
- "Raw audio never stored": requires the Phase 2 audio pipeline review.
- "never used to train AI models": requires every approved provider's terms to be re-checked.
- "Export or delete … from Settings": requires the Phase 5 export and deletion features.

The release checklist in `docs/IMPLEMENTATION_STATUS.md` tracks these.
