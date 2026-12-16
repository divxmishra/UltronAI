# 0012: Deterministic roadmaps and the Progress view

- **Date:** 2026-12-17
- **Status:** Accepted for development.
- **Relates to:** CLAUDE.md §6, §8, §3 (Progress), §21; decisions 0008 (match engine), 0009.

## Question

Roadmaps must be evidence-based, explain their assumptions, never use fabricated links, and
change only with the user's approval. No LLM is approved yet. What can ship honestly?

## Decision

- **Generator `roadmap-v1`.** A pure function of the deterministic match result for the goal's
  catalogue role, which uses confirmed profile facts only.
  - Missing required skill → basics, practice, small project.
  - Transferable (a related skill is confirmed) → a bridging task, then a small project.
  - Missing preferred skill → basics, practice.
  - Matched skills get no tasks.
- **Same inputs, same roadmap.** Each version stores its basis: catalogue version and review
  state, formula version, inputs hash, skill statuses and assumptions.
- **Approval.** Every version starts as `proposed`. Only an accepted version is active.
  - A confirmed profile change never edits the active roadmap. It marks an update as
    available, and the user can request a proposal with a diff (added/removed/unchanged) to
    accept or reject.
  - One open proposal at a time; older ones are superseded. Rejecting keeps the old version.
- **Shared foundations.** Task keys are `skill:template`, and progress is stored per user and
  key. The same foundation task therefore shows the same progress in every roadmap.
- **Schedule.** Due dates are computed from the start date and hours per week. Finished or
  skipped tasks take no time. "Reschedule from today" recovers from missed dates without
  losing progress.
- **Learning ≠ skill.** Task completion is never written to the profile. The roadmap shows,
  for each skill, learning tasks done and whether the skill is in the confirmed profile.
- **Resources.** Only ULTRON features (Learning Hub, Speaking practice, Interview Studio). No
  external links until a curated list is checked and reviewed. The UI says so.
- **Progress view.** It is computed from stored records only:
  - roadmap progress;
  - interviews grouped by role, type, language and rubric;
  - practice per mode, first versus latest filler rate;
  - Learning Hub counts.
  
  It shows no sample data, and when there is nothing yet it says so.

## Limitations

- Task templates are generic per skill. Richer, role-specific tasks and quizzes need an
  approved LLM or a reviewed resource catalogue.
- Requirements come from the draft role catalogue (0008). Goals outside the catalogue get no
  roadmap and are told why.
- Live vacancy patterns are not used yet because no job source is approved.

## Revisit when

- A curated free-resource list is reviewed by the developer.
- An LLM is approved, for task personalisation, with the same approval flow.
- A job source is approved, to weight skills by live demand.
