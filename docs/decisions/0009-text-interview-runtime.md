# 0009: Text interview runtime without an LLM

- **Date:** 2026-12-16
- **Status:** Accepted for development. The question bank is a **draft** and needs developer review.
- **Relates to:** CLAUDE.md §9, §11, §21; decisions 0005 and 0008.

## Question

Phase 1 needs a working text interview: planning, a server-authoritative session, follow-ups,
evaluation and a report. No LLM provider has been approved yet (0005 still needs the account
check and benchmark), so no private answers can be sent to one. What can be built honestly?

## Decision

1. **Question bank.** A versioned JSON bank: `questions-2026.12-draft.1`, 78 questions covering
   HR, behavioural, project templates and technical questions per catalogue skill. Technical
   questions list key points. The bank is marked `draft` in the API and the UI.
2. **Planning.** A deterministic planner (`bank.plan`), seeded by the session id, builds the plan
   before the interview starts. It uses the target role's catalogue skills plus the user's
   confirmed skills and projects. It covers different skills before it repeats one, never
   repeats a question, and stores easier and harder alternates for each slot. When fewer
   questions fit than the duration allows, the plan records that as a limitation. Custom topics
   are limited to topics in the bank, and the API says so.
3. **Session state machine.** The server owns the state: `planned → active ↔ paused | interrupted
   → completed | abandoned | expired`, and every transition is validated. Every client event
   carries a `client_event_id` that is unique per session, so a duplicate is never applied
   twice.
4. **Time.**
   - Only active time counts against the budget.
   - If the server receives no heartbeat for `interview_interrupt_after_seconds` (default 60),
     the session becomes `interrupted` from the moment of the last activity. A network outage
     therefore costs no time.
   - A reload interrupts the session, and the user must resume it explicitly.
   - When the budget runs out, a finishing window (default 120 s) applies. After it, the open
     question is recorded as *unanswered*.
   - An unstarted, paused or interrupted session expires after `interview_idle_expiry_hours`
     (default 48).
5. **Follow-ups and retries.** These are rule-based and generic ("Can you give a specific
   example?"), chosen from cues that are missing in the answer, such as action or result. The
   per-question cap is enforced by the backend (0–2). Follow-ups never contain expected content.
   An answer under 3 words gets one neutral reminder and one retry. Detecting a truly
   irrelevant answer needs an LLM and is not claimed.
6. **Adaptation.** After an English technical answer, coverage of 0.67 or more moves the next
   slot to its harder alternate, and coverage below 0.34 moves it to the easier one. The
   difficulty never moves more than one step from the user's choice.
7. **Evaluation (`baseline-v1`, rubric `rubric-2026.12-baseline.1`).**
   - It reports key-point coverage, which checks whether the words appear, not whether the answer
     is correct. Coverage is measured for English answers only.
   - It also reports delivery signals (length, sentence length, fillers in English and Hindi)
     and STAR structure cues.
   - Technical correctness, reasoning, completeness and an overall score are reported as
     `null` / "not assessed".
   - Skipped and unanswered questions are never scored as wrong.
   - Code-switching is never penalised.
8. **Reports.** The original report never changes. Disputes are stored per question. A
   reassessment re-runs the current evaluator and is stored separately. Comparisons only include
   earlier sessions with the same role, type and language, a difficulty within one step, and the
   same rubric version.
9. **LangGraph is deferred.** The runtime is deterministic Python with durable state in
   Postgres, which already gives resumability. LangGraph adds value once there are LLM nodes
   (planner, evaluator, coach) that need checkpointing and orchestration. It will be introduced
   then, with a Postgres checkpointer, rather than wrapped around deterministic code now.

## Alternatives considered

- **Send answers to a free LLM now.** Rejected. No provider has passed the privacy review, and
  the user must approve sending private content to a new provider (CLAUDE.md §0 rule 14).
- **Score correctness by keyword match.** Rejected. It would present a word check as a judgement
  of correctness, which is misleading.

## Known limitations

- The quality of the question bank is unreviewed, and so are the key points.
- Questions are in English only; answers can be in any of the three languages.
- The evaluator can't judge correctness, depth or reasoning.
- Rephrasing a question is not offered (it needs an LLM). The question text is always visible,
  so "repeat" is implicit.

## Revisit when

An LLM provider is approved. At that point, add an `llm-v1` evaluator under a new rubric
version, LLM-assisted follow-ups (bounded and validated), and the LangGraph planner and
evaluator graphs. Any report produced by an LLM must keep the baseline's honesty rules.
