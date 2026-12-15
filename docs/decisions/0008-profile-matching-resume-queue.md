# 0008 — Profile provenance, deterministic matching, resume extraction, job queue

**Date:** 2026-12-16 · **Status:** Accepted (development) · **Phase:** 1

## Questions
1. How are profile facts stored so that evidence, review and history are preserved (CLAUDE.md §6)?
2. How is career fit scored without letting an LLM do arithmetic (CLAUDE.md §7)?
3. How are resumes read while no LLM provider is approved (decision 0005)?
4. How do long-running jobs run at ₹0 without Redis/Celery (CLAUDE.md §18)?

## Decisions

### Profile facts
- Typed tables (education, skills, experience, projects, certifications) sharing provenance
  columns: `evidence_level` (declared / document / corroborated), `source_kind`, `source_ref`,
  `source_excerpt`, `confidence`, `review_state` (proposed / confirmed / rejected),
  `conflicts_with`, `uncertain_fields`, `decided_at`.
- Manual entries are confirmed and *declared*. Extracted entries are *proposed* and never
  reach the match engine until the user accepts them.
- A proposal that conflicts with a confirmed fact is flagged; only an explicit confirmation
  replaces the confirmed value (event `replace`, with before/after).
- Proposed skills are never "advanced" (capped at intermediate, flagged uncertain).
- Append-only `profile_events` holds before/after snapshots.
- Grades are stored exactly as entered with their grading system. No conversion.

### Matching (`match-v1`)
- Pure functions (`app/domains/career/engine.py`), with `as_of` passed in: same inputs and
  version give the same result.
- Eligibility is separate, with checks that are eligible / ineligible / unknown. Unknown stays
  unknown. Ineligible jobs are filtered out regardless of score.
- Weighted score, 0–100. Default weights are required skills 50, preferred 15, experience 20,
  education 10 and location 5; they are role-overridable and shown in the UI.
- Related-but-not-equivalent skills earn 0.25 credit and are labelled "Related".
- Overlapping experience months are counted once.
- Score history (`match_records`) gets a new row only when the inputs, formula or catalogue
  version change.
- Role catalogue `roles-2026.12-draft.1`: 17 roles. It is **draft**, written from general
  knowledge and not reviewed against live vacancies, and the UI says so on every career page.
  An admin review workflow arrives with the Admin Console (Phase 4).

### Resume extraction (`rules-v1`)
- Rule-based section/regex parsing. No network and no LLM. Every output is a proposal with a
  confidence, the source lines and the uncertain fields.
- Upload validation goes by signature and structure, not extension:
  - ZIP limits: 2,000 entries, 60 MB unpacked, ratio 120.
  - Macro/ActiveX packages and encrypted entries are refused.
  - XML is parsed with `defusedxml`.
  - PDF via `pypdf`, at most 300 pages.
  - Resumes are capped at 5 MB.
- Files are stored privately under server-generated keys (`var/storage`, refused if inside the
  web root).
- Deleting a resume removes:
  - its files and extracted text;
  - all pending and rejected suggestions from it;
  - confirmed facts that are still document-only.

  Facts the user edited or added are kept, and their link to the resume is cleared.
- When an LLM provider is approved, an LLM extractor can produce the same `Proposal`
  contract. Rules stay as the fallback.

### Job queue
- `background_jobs` table:
  - atomic claim with `FOR UPDATE SKIP LOCKED`;
  - idempotency keys;
  - at most 3 attempts with exponential backoff (5 s × 4ⁿ), then `dead`;
  - stale-lock recovery after 10 minutes.
- Worker: `python -m app.worker` (from `backend/`), one job at a time. When idle it polls with
  backoff from 1 to 10 s.

## Dependencies added (pinned; pip-audit clean on 2026-12-16)
- `pypdf==7.4.0` (BSD, pure Python)
- `defusedxml==0.7.1` (PSF)
- `python-multipart==0.0.34` (Apache-2.0, FastAPI form parsing)
- Dev only: `types-defusedxml`

`python-docx`/`python-pptx` were not added. A direct ZIP+XML reader needs no compiled `lxml`
and lets us enforce our own limits.

## Job sources
The source registry, the ingestion pipeline (exclusions, India filter, dedup, status evidence,
closing, staleness → unknown) and the kill switch (state `paused`/`disabled`, plus automatic
pause on a `restricted` signal) are implemented and tested with fake adapters. **No real source
is enabled.** Every candidate needs documented permission evidence and developer approval
(CLAUDE.md §7, §15, §22).

## Limitations
- Rule-based extraction misses unusual layouts and can't read scanned PDFs (no OCR).
- The draft catalogue covers 17 roles. Other goals are kept as typed and shown as "not scored".
- Score weights are a first, documented choice and are not calibrated against outcomes.

## Revisit
- When an LLM provider is approved (extraction quality).
- When the Admin Console exists (catalogue review).
- When the first job source is approved.
