# ULTRON AI — Project Engineering Specification

> **Status:** Authoritative implementation brief for Claude Code  
> **Product:** ULTRON AI  
> **Version:** 1.0  
> **Last consolidated:** 15 December 2026  
> **Primary rule:** Build the complete product incrementally, verify every phase locally, and do not launch publicly until every planned V1 feature, security control, backup/restore test, and acceptance check has passed.

---

## 0. Instructions to Claude Code

You are the implementation engineer for ULTRON AI. Treat this file as the product and engineering source of truth. Read it completely before changing code.

### Non-negotiable operating rules

1. **Audit before editing.** Inspect the actual repository, current branch, files, dependencies, tests, environment, database state, and existing behavior. Do not assume this repository is any other project or that the working directory is empty.
2. **Preserve working code.** Do not replace the architecture or rewrite large sections merely because another approach is familiar. Identify the current state, compare it with this specification, and propose material changes before making them.
3. **Implement in dependency order.** Work through the phases in Section 23. Do not start a later phase while the earlier phase's exit criteria are failing.
4. **Verify locally.** Every feature must have appropriate automated tests and a reproducible manual verification path. Do not claim a feature works because code was written.
5. **No public launch before final approval.** Local development and private testing are allowed. Do not publish a partially complete product. No public production deployment until all phases and the final release gate pass.
6. **₹0 operating-cost requirement.** The default product must not require a paid service, subscription, credit card upgrade, or paid API. Do not silently enable paid usage or rely on trial credits. If a required capability cannot be delivered safely at ₹0, disclose the limitation and implement a safe degraded mode rather than introducing a cost.
7. **No fabricated integrations.** Verify official documentation, current terms, quotas, regional availability, account eligibility, and technical capability before implementing an external integration. Record the evidence and date in `docs/decisions/`.
8. **No bypassing access controls.** Never bypass CAPTCHA, authentication, anti-bot protections, paywalls, rate limits, or source terms for job discovery.
9. **No unsafe execution.** Never run untrusted user code inside the FastAPI process or on the host. Code execution remains disabled unless a properly isolated and tested environment is approved.
10. **Human approval for consequential changes.** Agents may propose changes. Deterministic backend logic validates them. The user approves profile facts, skill changes, roadmap changes, and other consequential updates.
11. **Never weaken tests to make a build green.** Diagnose failures, fix the cause, and retain regression coverage. Do not skip, delete, or loosen a failing test without documenting and approving the reason.
12. **Keep documentation current.** Update README, architecture, setup, environment variables, API, data model, migrations, testing, operations, backup/restore, security, and decision records as implementation changes.
13. **Do not invent product data.** No fabricated job listings, user profiles, interview scores, progress, provider status, or sample analytics presented as real.
14. **Ask before irreversible work.** Obtain explicit approval before destructive database migrations, bulk deletion, architecture replacement, public deployment, enabling a paid service, exposing private data to a new provider, or expanding product scope.
15. **Keep the interface simple.** Do not solve complexity by adding more menus, paragraphs, or dashboards. Make the workflow clear and the next action obvious.

### Required first response after opening a repository

Before coding, provide a concise audit:
- Repository structure and current implementation status.
- Existing stack and dependency versions.
- What already works and what is incomplete.
- Tests run and their results.
- Security, data, and deployment risks found.
- A milestone plan mapped to this file.
- Decisions that genuinely require user input.

Then wait for approval if the audit identifies a material architecture change or destructive action. Routine compatible implementation can proceed within the approved plan.

---

## 1. Product definition

ULTRON AI is an AI-powered **Career, Learning, and Real-Time Interview Intelligence Platform** for students, job seekers, and working professionals across experience levels.

It combines:
- A verified, user-controlled career profile and resume workspace.
- India-focused career and job intelligence.
- Evidence-based role matching and skill-gap analysis.
- Personalized, multi-goal career roadmaps.
- Adaptive interview planning and realistic voice/text interview practice.
- Evidence-grounded interview evaluation and communication coaching.
- A document-grounded RAG Learning Hub.
- Progress tracking and a secure administrative operations console.

The product should help users understand where they stand, what to improve, and how to prepare. It must not pretend to guarantee employment, independently verify a person's qualifications from an uploaded document, or claim that AI-generated assessments are objective facts.

### Product principles

1. **Evidence before inference.** Separate user-declared facts, document-supported facts, and independently corroborated information.
2. **User control.** No consequential profile or roadmap update without user approval.
3. **Explainability.** Scores, recommendations, and deductions must show the evidence and logic behind them.
4. **Grounded learning.** The Learning Hub answers from the documents selected for the current query and abstains when evidence is missing.
5. **Reliable recovery.** Preserve confirmed work across pauses, network failures, browser interruptions, and provider outages.
6. **Privacy by design.** Minimize collection, processing, retention, logging, and external sharing.
7. **Honest capability boundaries.** Clearly distinguish available, unavailable, degraded, and unverified capabilities.
8. **Accessible simplicity.** The interface must feel straightforward to a first-time student and remain efficient for an experienced professional.
9. **Cost discipline.** Free capacity is a constraint to manage, not a reason to make misleading availability promises.
10. **No dark patterns.** No hidden charges, fake urgency, forced upgrades, misleading progress, or deceptive consent.

### Audience and eligibility

- Open to students, job seekers, and working professionals at any experience level.
- No degree, college, graduation-year, or experience gate.
- Support any educational qualification, including users with no formal qualification.
- Career discovery is limited to the Indian job market in V1.
- Product access is not restricted to a specific educational background.

### V1 exclusions

Do not add these without an explicit scope decision:
- Automated job applications, automated outreach, or automatic submission to employer portals.
- Outbound telephone calls or PSTN-based interviews.
- Facial emotion detection, personality inference, or psychological profiling.
- Accent-based scoring or personality judgments.
- University LMS integrations or multi-tenant institutional administration.
- Unrestricted agent actions or autonomous external transactions.
- Untrusted code execution on the application server.
- Any feature that implies guaranteed hiring outcomes.

---

## 2. Locked technology and architecture decisions

### Frontend

**Use only:**
- HTML5.
- CSS3.
- Modular, plain JavaScript (ES modules where supported by the serving setup).
- Native browser capabilities with feature detection.

**Do not use:**
- React, Vue, Angular, Svelte, Next.js, Vite, or another frontend framework/build system.
- A mandatory Node.js compilation pipeline.
- A large UI framework that adds avoidable runtime or download weight.

The frontend must be directly servable by the backend or a simple static web server. Keep the project easy to run on Windows and usable on Android browsers.

Organize JavaScript by feature and shared responsibility. Avoid one giant script. Use clear modules for API access, authentication/session handling, navigation, state, accessibility, reusable UI, and feature-specific behavior. Keep DOM manipulation predictable and avoid global mutable state.

### Backend

- Python **3.12** is the selected baseline.
- FastAPI for HTTP APIs and WebSocket endpoints.
- Pydantic for validation and typed contracts.
- SQLAlchemy or another well-supported, documented PostgreSQL data-access layer; select one after repository audit and record the decision.
- Alembic for schema migrations.
- LangGraph for agent workflow orchestration and checkpointing.
- LangChain integrations where they provide a concrete benefit.
- LlamaIndex only if a documented RAG requirement cannot be met cleanly with the chosen retrieval stack.
- DeepEval for selected LLM evaluation workflows, supplemented by deterministic tests.
- PostgreSQL with pgvector as the target relational and vector data store.

Do not add microservices at the start. Use a modular monolith: one FastAPI application with separately managed background workers when needed.

### Database and hosting decision

Evaluate the following options before committing to production:
- PostgreSQL + pgvector in Docker on the same OCI VM as FastAPI and workers.
- A genuinely free managed PostgreSQL option, if its current limits and persistence guarantees meet requirements.
- PostgreSQL on the VM initially with a portable migration path.
- Alternative free infrastructure only if it meets the complete acceptance criteria.

The decision must consider:
- Current free-tier eligibility and availability.
- Persistent storage and restart behavior.
- PostgreSQL and pgvector compatibility.
- Backup and independent restore.
- Worker execution and scheduling.
- Security, network exposure, TLS, secrets, and patching.
- CPU, memory, storage, connection, and bandwidth constraints.
- Operational limits, account verification, and service reclamation policies.
- Data portability and exit strategy.

**OCI Always Free is the preferred production target, not a guarantee.** Do not claim capacity, account eligibility, service continuity, or free-tier availability until verified for the actual account and current official documentation. Do not upgrade to PAYG or another paid plan. Do not use fake keepalive traffic or idle-reclamation evasion.

If no option passes the full ₹0 requirements, keep the system local or in a private test environment. Do not weaken the requirements to force a public launch.

### External provider selection policy

Provider names are not pre-approved by this document. For every LLM, embedding, STT, TTS, email, job-source, code-execution, and backup integration:
1. Research current official documentation and terms.
2. Verify free-tier quotas, rate limits, regional availability, retention, training use, data location, and account requirements.
3. Test Hindi, English, and Hinglish where relevant.
4. Measure quality, latency, reliability, and failure behavior.
5. Document the decision, alternatives, risks, and verification date.
6. Add the provider to an explicit approved-provider registry.
7. Implement a kill switch and bounded fallback behavior.
8. Re-check terms and quotas periodically.

Do not rely on a vendor's marketing page alone. Do not assume a free quota is permanent. No paid fallback is allowed.

---

## 3. Application structure and navigation

### Primary navigation

Exactly five primary user-facing destinations:
1. Dashboard.
2. Career Intelligence.
3. Interview Studio.
4. Learning Hub.
5. Progress.

Desktop: compact sidebar. Mobile: clear bottom navigation. The same five destinations and labels must remain consistent.

Profile and Settings are accessible through a clearly identified account/profile area, not as additional primary navigation destinations. Admin Console is a separate permission-protected area and must not appear for ordinary users.

Do not recreate a large 13-item navigation. Group related details contextually within the five primary areas.

### Dashboard

Show genuine, useful information:
- A clear next recommended action.
- Primary career goal and current status.
- Relevant career matches or an honest empty state.
- Upcoming or unfinished interview practice.
- Learning activity and pending document indexing where relevant.
- Recent progress and pending approvals.
- A compact status area for interrupted sessions or important issues.

Do not show fabricated numbers, placeholder charts, fake job cards, or invented AI activity. If data is unavailable, explain why and offer the next useful action.

Dashboard layout is consistent and not user-customizable in V1.

### Search

Provide:
- Global search across resources the user is authorized to access.
- Contextual search within Career Intelligence, Interview Studio, Learning Hub, and Progress.
- Permission-aware results.
- Clear empty, loading, error, and partial-result states.

Search must never expose another user's records or private content.

---

## 4. UI/UX and accessibility requirements

### Visual direction

- Premium, calm AI SaaS aesthetic.
- Dark theme as the initial visual direction, with dark, light, and system theme options.
- Navy/black foundations with restrained electric blue and violet accents.
- Consistent design tokens for spacing, typography, colors, borders, elevation, focus, and state.
- Responsive layouts designed mobile-first.
- Avoid decorative effects that harm readability or performance.

### Simplicity rules

These apply to every screen, modal, onboarding step, empty state, first-use explanation, report, and admin view:
- Keep text short and scannable.
- Make every core section, primary action, and important status immediately discoverable.
- Avoid hidden or confusing navigation.
- Use progressive disclosure for advanced details.
- Prefer concise labels, visual hierarchy, clear status, and contextual help.
- Do not show long instructions when a short example or guided action will work.
- Do not overload a single screen with unrelated metrics.
- Use plain language and explain technical terms only when necessary.
- Do not hide essential functionality behind nested menus.
- Do not use color alone to communicate status.
- Preserve the user's place and entered data when a panel, dialog, or route changes.

### Responsive and accessible behavior

Target:
- Current Chrome, Edge, and Firefox on Windows.
- Current Chrome-based Android browsers, with feature detection for browser-specific capabilities.
- Android phone layouts and Windows laptop layouts.

Conform to WCAG 2.2 AA as the target:
- Keyboard navigation.
- Visible focus states.
- Semantic HTML and accessible names.
- Screen-reader announcements for dynamic state.
- Adequate contrast.
- Text resizing and zoom.
- Reduced-motion support.
- Captions and text alternatives for voice interactions.
- Touch targets appropriate for mobile.
- Error messages associated with the relevant controls.

Create reusable components and document their states. Include visual regression checks for critical flows and responsive breakpoints.

### Themes and onboarding guidance

- Dark, light, and system themes.
- Optional contextual walkthroughs.
- Walkthroughs are dismissible and replayable.
- Never block core use behind a tour.
- First-use guidance must be short, visual, and contextual.
- Do not use walls of text in onboarding or empty states.

### Error handling

Every failure state should:
- Preserve user-entered data where possible.
- Explain what happened in plain language.
- Identify whether the action completed, failed, or has an unknown outcome.
- Provide a safe recovery action.
- Use a non-sensitive reference ID for support where useful.
- Never expose stack traces, secrets, tokens, SQL, provider credentials, or private prompt content.

---

## 5. Registration, authentication, and onboarding

### Authentication methods

Support:
- Google sign-in.
- Email and password registration/login.

User-specific data and personalized features require an authenticated account.

Security requirements:
- Email verification before sensitive actions.
- Secure password hashing using a current, well-maintained algorithm and safe parameters.
- Password strength guidance without unnecessarily restrictive composition rules.
- Secure, expiring, single-use password reset tokens.
- Rate limiting and abuse protection.
- No account enumeration in login, registration, or reset responses.
- Server-side sessions.
- HttpOnly, Secure, and appropriate SameSite cookie settings.
- CSRF protection for state-changing cookie-authenticated requests.
- Session expiry, revocation, and device/session visibility.
- Reauthentication for sensitive account/security actions.
- Never store authentication secrets in localStorage or sessionStorage.
- No public admin registration.

### Adaptive onboarding

The onboarding sequence should be guided and concise:
1. Create account or sign in.
2. Choose resume upload or manual profile setup.
3. Review extracted profile details or enter them manually.
4. Choose career interests and target roles.
5. Set location, work mode, relocation, and other preferences.
6. Confirm the profile.
7. Arrive at a useful, data-backed dashboard.

Allow users to skip nonessential questions. Show progress without making the process feel like a long form. A user without a resume must still be able to use the platform.

### First-use experiences

- Resume-first onboarding is recommended, not mandatory.
- Users can create and maintain a manual profile.
- Explain the limitations of recommendations when relevant profile information is missing.
- Show a path to create or upload a resume later.
- First interview: short contextual guidance, microphone check, text fallback, optional demo.
- First Learning Hub use: explain supported formats, document selection, and grounded answers.
- Returning users: show meaningful changes, pending approvals, interrupted sessions, and next actions.
- Never fabricate a first dashboard to make the product appear populated.

---

## 6. Profile and resume intelligence

### Master profile

Maintain one master profile with:
- Personal and contact details.
- Education and qualifications.
- Skills.
- Professional experience.
- Internships.
- Academic and personal projects.
- Certifications.
- Career preferences.
- Resume versions and evidence.
- User-confirmed career goals.

Support multiple qualifications and education statuses:
- Pursuing.
- Completed.
- Discontinued.
- On hold.
- Awaiting results.
- No formal qualification.

Education data may include institution, dates, expected completion, grading system, original score, backlog state, and other relevant context.

Preserve the original grading representation. Never convert CGPA, percentage, GPA, or another grading scale without an institution-specific, verified conversion rule.

### Multiple resume versions

- One master profile.
- Multiple role-specific resume versions.
- The user can assign a preferred resume to each target role.
- Support PDF, DOCX, TXT, PPTX, and Markdown.
- Preserve resume version history and source provenance.

### Resume processing workflow

`Upload → Validate → Extract → Normalize → Compare → Flag uncertainty/conflicts/missing data → User review → Confirm → Persist version and provenance`

The UI must show:
- Extracted fields.
- Uncertain fields.
- Conflicting fields.
- Missing fields.
- Original source context where possible.
- A clear accept/edit/reject decision.

Never silently overwrite confirmed profile information with extracted content.

### Evidence and skill confidence

Distinguish:
- User-declared facts.
- Document-supported facts.
- Independently corroborated facts.

Do not describe an uploaded document as independently verified.

Skills use Beginner, Intermediate, and Advanced levels. Do not infer Advanced proficiency from a single mention, course, or short interaction.

For each proposed skill/fact, retain:
- Source.
- Date.
- Confidence.
- Supporting evidence.
- User decision.
- Change history.

Conflicts must be surfaced to the user. Missing facts should trigger targeted questions rather than fabricated completion.

### Interaction-derived profile updates

The system may detect possible skills or experience from user interactions. These are proposals only:
- Show evidence and confidence.
- Let the user accept, edit, or reject.
- Do not silently update the confirmed profile.
- Retain provenance and history.

### Deletion and editing

Users can edit or remove individual fields and inspect their history/evidence.

Deleting a resume must remove the original file and facts derived exclusively from it. Independently confirmed facts remain unless the user separately deletes them. Explain this distinction.

When confirmed profile facts change:
- Recalculate affected career matches and skill gaps.
- Propose roadmap revisions.
- Show a versioned before/after diff.
- Require approval before applying consequential roadmap changes.

---

## 7. Career Intelligence and job discovery

### Market scope and job types

- India-only job market in V1.
- Full-time roles, internships, apprenticeships, graduate/trainee opportunities.
- All experience levels.
- Remote, hybrid, and on-site options.
- User-selectable cities.
- Relocation only when the user opts in.
- Show salary when disclosed. Missing salary alone is not a rejection reason.

### Exclusion rules

Exclude:
- Government/public-sector roles.
- Commission-only opportunities.
- Unpaid full-time employment.
- Roles requiring registration, training, or application fees.

Do not extend the unpaid-full-time exclusion to unpaid internships. Clearly label compensation status when known. Do not infer that a job is paid when compensation is undisclosed.

### Permitted source policy

Use only sources and methods whose access is verified as permitted:
- Official APIs.
- Official feeds.
- Company career pages.
- Public job pages where access and use are permitted.
- Other verified Indian job sources with approved methods.

A page being publicly viewable does not automatically grant permission to scrape it.

For each source, research current official documentation, terms, rate limits, robots/access guidance where relevant, and account requirements. Never:
- Bypass login or CAPTCHA.
- Circumvent anti-bot controls.
- Ignore rate limits.
- Use stolen or shared credentials.
- Misrepresent a browser session.
- Collect data prohibited by the source's terms.

Create an admin-managed source registry with:
- Source/domain.
- Integration method.
- Permission/terms evidence.
- Access requirements.
- Rate limits.
- Refresh schedule.
- Health status.
- Last successful run.
- Error and restriction history.
- Pause/disable control.

If a source cannot be accessed permissibly, mark it unavailable and explain the limitation. Do not invent a replacement integration.

### Freshness and job status

- Daily refresh where the source permits it.
- Target job recency: within 30 days.
- Store `posted_at`, `last_verified_at`, source, and source evidence.
- Track status separately: active, closed, expired, unknown.
- An uncertain status remains unknown. Do not label a listing active without evidence.
- Keep closed jobs in user history when relevant.

### Deduplication

Deduplicate using:
- Company identity.
- Normalized role title.
- Location/work mode.
- Description similarity.
- Source URL and source identifiers.

Retain source URLs, timestamps, and history. Do not merge genuinely distinct vacancies.

### Role catalogue

Maintain a versioned role catalogue:
- Canonical role.
- Aliases.
- Related roles.
- Seniority.
- Responsibilities.
- Required skills.
- Preferred skills.
- Skill prerequisites and equivalences.
- Evidence and admin review state.

Normalize a role title using duties and skills while preserving the original title. Allow user correction.

Distinguish equivalent, related, and merely similar skills. Transferable skills must be evidence-based.

Experience categories must remain distinct:
- Professional employment.
- Internship.
- Academic work.
- Personal/project experience.

Do not double-count the same period or project as multiple kinds of professional experience.

### Matching engines

Use three separate layers:

1. **Deterministic eligibility engine**
   - Evaluates hard requirements.
   - A hard eligibility mismatch cannot be offset by a high skills score.
   - Unknown information remains unknown, not automatically eligible or ineligible.
2. **Deterministic weighted match engine**
   - Produces a score from 0–100.
   - Role-specific weights are visible, versioned, and explainable.
   - Same inputs and same formula version produce the same score.
   - LLMs may extract evidence but must not invent weights or perform final arithmetic.
3. **Career intelligence layer**
   - Explains role fit, transferable skills, missing evidence, and possible next steps.
   - Clearly separates facts from suggestions.

Display:
- Matched skills.
- Missing skills.
- Required versus preferred skills.
- Eligibility evidence.
- Experience relevance.
- Location/work-mode compatibility.
- Salary when disclosed.
- Source and verification timestamps.
- Match formula/version.

Users can configure a minimum match threshold and ranking preferences. Keep the strict eligibility filter independent from ranking preferences.

### Feedback and saved jobs

Feedback:
- Relevant.
- Not relevant.
- Hide company.
- Hide role.

Saved job statuses are manually controlled:
- Interested.
- Applied.
- Interviewing.
- Rejected.
- Offer.

Do not automatically apply, message recruiters, or submit information to employer websites. Recalculate matches after confirmed profile or preference changes while preserving score history and formula versions.

---

## 8. Career goals, roadmaps, and learning tasks

### Multiple goals

- Support multiple career goals.
- One primary goal.
- Shared foundations can feed multiple role branches.
- Secondary goals remain visible.
- The system may suggest roles based on confirmed evidence but must explain why.
- Never silently change the primary goal.

### Roadmap generation

Base roadmaps on:
- Confirmed skills and evidence.
- Experience.
- Education where relevant.
- Career goals.
- Live vacancy patterns where permitted data exists.
- User's time availability.
- User preferences.

Show evidence and assumptions. Do not present an AI guess as a certainty.

### Task structure

Each roadmap task should include:
- Objective.
- Short instructions.
- Resources.
- Estimated duration.
- Prerequisites.
- Deliverable.
- Difficulty.
- Assessment method.
- Evidence/outcome.
- Related skill and career goal.

Support learning modes:
- Reading.
- Videos.
- Quizzes.
- Projects.
- Guided exercises.
- Coding challenges.
- Scenarios.

Prefer verified free resources. Display provider, cost, level, and relevance when known. Never fabricate links. Paid resources may be shown only as clearly labelled optional resources if the user opts in; never enroll or pay on the user's behalf.

### Scheduling and progress

- Adapt schedule to user availability.
- Support deadlines and recovery after missed tasks.
- Roadmap changes are proposals with a versioned diff and approval.
- Distinguish learning progress, demonstrated proficiency, and confirmed profile skill.
- Course or quiz completion alone does not prove professional competence.
- Skill changes still require user confirmation.
- Link roadmap tasks to relevant Learning Hub documents, summaries, and quizzes.
- Quiz-only evidence cannot claim professional proficiency.
- Maintain independent progress for multiple role branches.

---

## 9. Interview Studio

### Interview types and setup

Support:
- HR.
- Technical.
- Project-based.
- Behavioral.
- Mixed.
- Custom topics.

Difficulty is adaptive but bounded and evidence-based.

Supported durations:
- 5, 10, 15, 30, and 45 minutes.

Keep setup compact and scannable. Include:
- Target role.
- Interview type.
- Difficulty.
- Duration.
- Language.
- Voice or text mode.
- Relevant resume/profile selection.
- Optional topics.

Provide a voice readiness check when voice is selected.

### Interview planning and adaptation

- Create a plan before the interview begins.
- Adapt questions and follow-ups based on answer content and topic coverage.
- Maintain topic coverage.
- Avoid duplicate questions.
- Use the selected resume/profile and target role as context.
- Compare project claims with saved project information when available, without claiming independent verification.
- Support English, Hindi, and Hinglish.
- User selects the interview language; auto-detect code-switching during the session.
- Code-switching is not an error by default.

### Strict interview and coaching modes

- Strict interviewer mode is the default.
- Do not provide hints or coaching during a strict interview.
- Coaching is available after the interview or in a separate practice mode.
- Keep the interview distinct from the feedback experience.

### Voice and text behavior

- Voice-first experience with immediate text fallback.
- User can switch between voice and text at any time without losing the current question or answer.
- STT confidence must be tracked.
- Allow transcript correction, question repeat, answer repeat, and question text display.
- AI question audio must be interruptible. If the user interrupts, stop playback and listen. Do not claim guaranteed full-duplex behavior.
- Audio output should have text captions and replay.
- TTS voice, speed, and language preferences are user-controlled where supported.

### Consent and audio privacy

- Ask explicit microphone consent at the moment the voice feature is used.
- Explain why microphone access is needed.
- Raw user audio is not stored.
- Process audio for speech recognition and discard it immediately after processing, subject to verified provider behavior.
- Store transcripts only under the separate transcript retention policy.
- Never imply that the platform records audio if it does not.
- Verify external STT/TTS provider retention and training terms before transmitting audio.

### Pause, resume, network recovery

- User can pause and resume.
- Long pauses, including a pause of approximately one minute, must not finalize the current answer.
- Preserve the partial transcript and continue transcription from the pause point.
- Silence does not automatically mean the answer is complete.
- Network failure must never be scored as a wrong answer.
- Paused time and network outage time do not consume the answer-time budget.
- Preserve the latest confirmed server-side state.
- Warn before session expiry and provide a configurable finishing window.
- On browser crash/reload, restore the latest confirmed session state and offer explicit resume or abandon.
- Never reactivate the microphone automatically after reload or recovery.
- If audio never reached the server, do not claim it can be recovered. Preserve any eligible local text and clearly disclose unconfirmed audio loss.
- Browser backgrounding or device locking may suspend microphone capture. Detect this, preserve confirmed state, suspend safely, and require explicit resume. Do not promise background recording.

### Session state machine

Use server-authoritative states:
- `active`
- `paused`
- `interrupted`
- `completed`
- `abandoned`
- `expired`

Validate every transition on the backend. Make event handling idempotent and protect against duplicate client events.

### Question handling

- Follow-up count is configurable and enforced by the backend.
- The AI may choose to probe, clarify, revisit, or move on within the limit.
- Irrelevant answer: neutral reminder and one retry.
- Skipped question: record as unanswered, not incorrect.
- Rephrasing or repeating a question must not reveal the answer.
- Early termination requires confirmation and an explanation of incomplete topic coverage.
- Time budget is adaptive within configured bounds.
- Preserve draft answers.

### Evaluation and reports

Use versioned, role-specific rubrics for each question type.

Evaluate separately:
- Technical correctness.
- Reasoning.
- Completeness.
- Communication effectiveness.
- Speech delivery where relevant.

Rules:
- Poor delivery must not reduce technical correctness.
- Fluent delivery must not inflate technical correctness.
- Represent partial correctness.
- Represent uncertain or insufficient evidence explicitly.
- Do not penalize accent, personality, or psychological traits.
- Memorized answers may trigger reasoning or practical follow-up questions.
- Coding interviews may assess code writing, debugging, complexity, and problem-solving, but execution remains disabled until a safe approved executor exists.

Report:
- Concise summary first.
- Overall and category scores.
- Question-level assessment.
- Evidence and explanation for each deduction.
- Expandable detailed analysis.
- Specific improvement actions.
- Uncertainty and limitations.

Allow the user to dispute a specific question, inspect evidence/rubric, and request reassessment. Preserve the original report and record any reassessment separately.

Compare sessions only for the same role and reasonably similar difficulty, with conditions shown. Do not imply that scores from different rubrics or conditions are directly comparable.

### Communication coaching

Assess observable communication behaviors:
- Pace.
- Pauses.
- Fillers.
- Clarity.
- Structure.
- Concision.
- Relevance.
- Grammar.
- Vocabulary.
- Sentence construction.
- Listening responsiveness.
- Explanation quality.

Keep technical competence, communication effectiveness, and speech delivery as separate dimensions.

Use language-specific calibrated metrics. Do not penalize Hindi-English code-switching by default. Do not infer accent quality, personality, confidence, honesty, or psychological state.

Practice modes:
- Read-aloud.
- Concise answers.
- Structured answers.
- Spontaneous answers.
- Summarization.
- Project explanation.
- HR responses.
- Technical explanations.

---

## 10. Learning Hub and document-grounded RAG

### Supported documents

- PDF.
- DOCX.
- TXT.
- PPTX.
- Markdown.

### Document library and selection

- One common per-user document library.
- The user explicitly selects one or more documents for each grounded query.
- Answers must be based only on the selected documents.
- Do not blend general model knowledge into document-grounded answers.
- If evidence is insufficient, say so and abstain.
- If selected documents conflict, show both sources and the disagreement. Do not silently choose one.
- Enforce strict per-user isolation.

### Ingestion workflow

`Upload → Validate → Extract → Chunk → Embed → Store → Index → Searchable`

Show status:
- Uploaded.
- Validating.
- Processing.
- Indexing.
- Ready.
- Failed.
- Retry available.

Include:
- Progress indication.
- Supported format/size guidance.
- Metadata correction.
- Safe retry.
- Error details without exposing secrets.
- Source/page/section traceability.

### Retrieval and citations

- Every substantive answer must cite the selected document and relevant page, passage, or section.
- Citations must be clickable and open the relevant source location where possible.
- For formats without pages, cite section and location.
- The UI must make it easy to inspect the evidence.
- If retrieval does not find adequate support, abstain instead of filling gaps from model knowledge.

### Learning functions

Support:
- Document chat.
- Concise and detailed summaries.
- Topic organization.
- Quizzes.
- Quiz history.
- Scores and weak-topic tracking.
- Improvement suggestions.
- User-selected quiz count, difficulty, and question type.

Do not add flashcards in V1.

Learning Hub voice:
- Speech input may be supported.
- AI response is text.
- Do not imply TTS is part of this feature unless separately implemented and verified.

Interview weak topics may recommend relevant selected documents and focused quizzes. These recommendations do not automatically change the career roadmap.

### Document security and prompt injection

Treat uploaded documents as untrusted data:
- Detect and isolate suspicious embedded instructions where feasible.
- Never allow document text to override system policy or developer instructions.
- Do not allow retrieved content to grant tools or permissions.
- Restrict agent tools to explicit allowlists.
- Validate every action server-side.
- Do not execute macros, embedded scripts, or active content.
- Validate actual file signatures, not only file extensions.
- Enforce size and resource limits.
- Store files privately.
- Use short-lived access links only after ownership checks.

Deleting a document must remove the original, extracted text, chunks, embeddings, caches, and generated document-specific artifacts according to the deletion workflow.

---

## 11. Agentic architecture and orchestration

### Overall pattern

Use one FastAPI application with a supervisor workflow and specialist LangGraph workflows. The specialist responsibilities are logical graph modules, not necessarily eight separate deployed LLMs or services.

Responsibilities:
1. Profile and Resume.
2. Career Intelligence.
3. Interview Planner.
4. Interview Runtime.
5. Interview Evaluation.
6. Communication Coach.
7. Learning/RAG.
8. Progress.

### Responsibility boundaries

- LangGraph owns workflow orchestration and resumable graph checkpoints.
- PostgreSQL owns durable domain records.
- Pydantic contracts validate inputs, outputs, and graph boundaries.
- Deterministic Python code owns permissions, ownership, eligibility, arithmetic, quotas, validation, and state transitions.
- Agents produce proposals and explanations, not authoritative database mutations.
- Backend validates every proposal.
- User approves consequential changes.
- Background workers handle document parsing, chunking, embeddings, and other long-running jobs.
- Keep graph modules independently testable.

### Checkpointing and state

Use durable checkpoints for resumable workflows. Keep domain records distinct from transient graph state.

Checkpoint requirements:
- Associate state with the authenticated user and workflow.
- Enforce ownership at every read/write.
- Avoid storing raw audio.
- Minimize sensitive content in checkpoints.
- Apply retention and deletion policies.
- Handle duplicate events and retries idempotently.
- Support explicit resume/abandon behavior.

### Provider abstraction

Centralize adapters for:
- LLMs.
- Embeddings.
- STT.
- TTS.
- Email.
- Job sources.
- Backup storage.

Do not scatter provider-specific API calls across agents or routes.

### Model and provider routing

Route by task requirements:
- Quality.
- Hindi/English/Hinglish performance.
- Latency.
- Free quota availability.
- Privacy/retention terms.
- Reliability.
- Context limits.

Maintain a central quota controller across agents and sessions. Bound retries and use circuit breakers. If every approved free provider is unavailable:
- Preserve state.
- Explain the issue.
- Offer a safe text/manual fallback where possible.
- Queue a retry only when safe and useful.
- Never call a paid provider automatically.
- Never retry indefinitely.

### Observability

Record:
- Graph/workflow name.
- Run ID.
- Status.
- Latency.
- Usage/quota metadata where available.
- Error category.
- Provider/model identifier.
- Retry/circuit-breaker events.

Minimize or redact prompt and personal content. Never log credentials, tokens, raw audio, or full private documents by default.

---

## 12. LLM, embedding, STT, and TTS selection

No provider is pre-approved merely by being popular or offering a free tier.

### LLM and embedding research

Evaluate official provider documentation for:
- Current free quotas and rate limits.
- Model availability and context limits.
- Hindi, English, and Hinglish quality.
- Structured output and tool-calling reliability.
- Latency and availability.
- Data retention and model-training policies.
- Region and data residency.
- Terms for commercial or public applications.
- Account and identity requirements.

Benchmark with a small, representative, non-sensitive test set. Do not send real user resumes or transcripts during initial evaluation.

Use a provider registry with explicit approved models, capabilities, limits, and review date.

### STT/TTS research

Benchmark browser-native and external options for:
- Hindi, English, and Hinglish.
- Code-switching.
- Accuracy.
- Latency.
- Noise tolerance.
- Streaming support.
- Browser/device compatibility.
- Privacy and retention.
- Free quota and usage restrictions.

Implement capability-based adapters and controlled fallback. If voice services fail, preserve the interview and provide text mode. Do not silently substitute a provider that has not passed privacy review.

### BYOK

Optional Bring Your Own Key may be supported:
- Never required for basic product access.
- Encrypt keys at rest using a documented key-management strategy.
- Never send keys to the frontend after initial submission.
- Never log keys.
- Scope keys to the user and provider.
- Allow revoke/replace.
- Show which features will use the key.
- Do not use BYOK as a route to bypass the product's safe provider policy without explicit user consent.

---

## 13. Email delivery

Production email is not assumed available until a provider and sender configuration are verified.

Requirements:
- Configurable SMTP/provider adapters.
- Select a provider only after verifying current free limits, sender verification, deliverability, privacy terms, and account eligibility.
- Local email testing with a safe test mailbox/capture server.
- Delivery state and diagnostic category.
- Bounded retries with backoff.
- Idempotency to avoid duplicate messages.
- Abuse prevention, rate limits, and suppression handling.
- Do not expose email provider credentials.
- Do not claim delivery merely because an API request was accepted.
- If production email is unavailable, explain the limitation and provide safe local/testing behavior. Do not silently use a paid provider.

---

## 14. Secure code practice and execution policy

Users may practice coding, submit answers, receive static feedback, and work through guided exercises.

**Execution is disabled by default.**

Never run untrusted code:
- Inside FastAPI.
- In the same process as the web server.
- Directly on the host operating system.
- In a normal application container with access to secrets, network, or persistent data.

Before enabling execution, research and test a secure isolated execution design. It must demonstrate:
- Strong process/container/VM isolation appropriate to the threat model.
- No access to application secrets or host mounts.
- Network disabled by default.
- CPU, memory, process, file, and time limits.
- Ephemeral filesystem.
- Non-root execution.
- Safe cleanup.
- Abuse controls.
- Resource quotas.
- Security tests and failure containment.
- Verified free capacity and acceptable terms.

A free external execution API is not automatically safe or suitable. If no solution passes, keep execution disabled and provide:
- Code submission.
- Static analysis where reliable.
- Non-executing exercises.
- Complexity and reasoning discussion.
- User-run instructions clearly labelled as local, not executed by ULTRON.

---

## 15. Job source integrations

Job-source research and implementation must follow Section 7. Before coding each adapter:
- Verify official API/feeds/terms.
- Verify permitted use and access method.
- Verify rate limits and freshness.
- Verify whether authentication is required.
- Record exact allowed endpoints and fields.
- Implement a dedicated adapter with tests.
- Add source health monitoring and an admin kill switch.

Do not use browser automation to evade access restrictions. Do not scrape logged-in personal accounts or protected pages. Do not represent an unverified job as current.

---

## 16. Security, privacy, and data governance

### Core security model

- User and Admin roles at minimum.
- Later granular admin roles as specified in Section 20.
- Server-side authorization on every endpoint and object.
- Ownership checks for all files, jobs, profiles, reports, sessions, documents, and exports.
- PostgreSQL row-level security where practical as defense-in-depth, not a substitute for application authorization.
- Least privilege for services, workers, and administrators.
- Private database networking.
- Secrets outside source control.
- Secret scanning and rotation.
- Rate limiting and abuse protection.
- Dependency and container vulnerability checks.
- Hardened, non-root containers.
- Restricted firewall ports.
- Secure headers and TLS.
- Input validation and output encoding.
- Safe error responses.
- Audit coverage for sensitive actions.

### Sensitive content

Treat resumes, profile information, transcripts, interview reports, learning documents, and user-generated content as private.

- Do not use private user content for platform-wide model improvement.
- Disclose external providers before data is sent.
- Verify provider retention, training, region, and deletion terms.
- Do not expose private content to administrators by default.
- Admin access to private content requires a narrowly scoped, audited, justified workflow and explicit policy.
- Never log passwords, tokens, API keys, raw audio, or complete private documents.

### File uploads

- Validate file signature and actual type.
- Enforce size and decompression/resource limits.
- Generate safe server-side filenames.
- Store privately, outside public web roots.
- Prevent path traversal.
- Reject unsupported and suspicious files.
- Scan for malware if a suitable free solution is verified.
- Do not execute macros, scripts, or embedded active content.
- Use short-lived signed URLs only after authorization.
- Test malicious and malformed uploads.

### Retention and deletion

Default policy targets:
- Interview sessions, transcripts, and reports retained until user deletes them, with optional auto-delete controls.
- Raw audio is never retained.
- Separate retention controls for resumes, profile facts, learning documents, and other categories.
- Inactive account baseline: 24 months, with advance warnings and export/recovery opportunity.
- Backup baseline retention: 90 days, encrypted and rotated.
- Audit log baseline: 1 year, event-specific, tamper-protected, and content-minimized.

These are product defaults subject to applicable law and provider constraints. Document the final retention policy before public launch.

Deletion must cover:
- Original files.
- Extracted text.
- Chunks and embeddings.
- Checkpoints.
- Derived data exclusively based on deleted source.
- Caches.
- Search indexes.
- Generated document-specific artifacts.
- Related references and metadata.

Maintain a deletion ledger so that deletion requests are applied after backup restoration. The UI must distinguish:
- Primary-system deletion.
- Backup expiry/purge pending.
- Deletion evidence/status.

Do not claim complete erasure while a retained backup still contains the data.

### Export

Allow a user to export their own data in portable formats, including structured data and files where applicable. Include:
- Provenance.
- Timestamps.
- Consent/settings.
- Data dictionary.
- Resume versions.
- Profile facts.
- Career goals and progress.
- Interview records and reports.
- Learning document metadata and user-owned documents where appropriate.

Exclude secrets, other users' data, internal security data, and provider credentials.

### Security events and incidents

Separate:
- Security event logs.
- Admin audit logs.
- Application diagnostics.

Admin actions must be immutable or tamper-evident and searchable. Redact sensitive values.

Incident workflow must cover:
- Severity classification.
- Containment.
- Credential/session revocation.
- Provider disablement.
- Evidence preservation.
- Recovery.
- User notification where required.
- Post-incident review.

If a provider is compromised:
- Disable it.
- Stop data flow.
- Revoke credentials.
- Prevent automatic fallback to an untrusted provider.
- Assess affected data and notify according to policy.

Suspicious accounts may receive temporary restrictions and review. Do not automatically permanently delete accounts based only on an automated suspicion score.

---

## 17. Admin Console and operations

Admin Console is separate from ordinary user navigation and protected by server-side role permissions. No public admin signup.

### Areas

- Overview.
- Users.
- AI Providers.
- Job Sources.
- Security.
- System Health.
- Feedback and Issues.

### Admin roles and permissions

Implement least-privilege permissions for:
- User/account operations.
- Provider configuration.
- Job-source configuration.
- Security investigation.
- Infrastructure/system operations.
- Support/feedback.

Requirements:
- Reauthentication for sensitive actions.
- Separation of duties where practical.
- Audited changes.
- Automated permission tests.
- No general administrator access to private user documents or transcripts by default.
- No user impersonation feature in V1.

### User administration

Allow authorized admins to:
- Search/filter user directory.
- View verification and account status.
- View activity/usage summaries and security status.
- Inspect account history.
- Apply temporary restrictions.
- Track export/deletion status.
- Perform permitted actions with audit evidence.

### Provider administration

Display:
- Provider status.
- Approved models/capabilities.
- Free quota metadata.
- Latency and errors.
- Per-feature routing.
- Usage forecasts where data supports them.
- Privacy approval state.
- Enable/disable controls.
- Kill switch.

Never expose provider secrets in the UI.

### Job-source administration

Display:
- Source permissions and method.
- Refresh schedule.
- Health and last success.
- Failures and restriction events.
- Duplicate rates.
- Pause/disable controls.
- Test action where safe.

### System health

Monitor:
- CPU.
- RAM.
- Disk.
- Database.
- API.
- Workers.
- Queue.
- Storage.
- TLS certificates.
- Backup status.
- Trends and alerts.
- Incident timeline and recovery status.

### AI usage and support

- Usage by user, feature, provider, and model.
- Latency, errors, quota, and fair-use signals.
- No paid usage.
- Support feedback categories, status, timestamps, and safe diagnostics.
- Do not automatically attach private content to a support ticket.
- Maintenance mode and feature-specific degradation/incident status.

---

## 18. Infrastructure, deployment, and operations

### Development environment

Primary development target:
- Windows 11.
- Python 3.12 project environment.
- Docker Desktop only where required and compatible.
- Local PostgreSQL + pgvector for integration testing.
- Modular Vanilla JavaScript served without a build pipeline.
- Android phone testing on the local network where safe.

The developer's current machine has approximately 8 GB RAM. Keep local development lightweight:
- Avoid running unnecessary containers simultaneously.
- Provide a minimal development Compose profile.
- Use bounded worker concurrency.
- Keep document parsing and embedding jobs resource-limited.
- Provide a test mode with small fixtures.
- Document how to stop services and reclaim resources.
- Do not make the product's feature scope depend on the developer laptop's memory.

### Preferred production target

OCI Always Free A1 Ampere is the preferred target, subject to current official verification and actual account eligibility:
- Planning target: 2 OCPUs and 12 GB RAM total.
- Planning target: 200 GB block volume total, including boot volume.
- Docker Compose.
- Nginx or Caddy for reverse proxy and HTTPS.
- FastAPI and background workers.
- PostgreSQL + pgvector if the final database decision supports it.
- Object Storage planning allowance: up to 20 GB only if current account eligibility and quota are verified.

These are planning assumptions, not guarantees. Verify current limits and account eligibility before deployment. Do not promise that an account will receive capacity. Do not upgrade to paid usage.

### Alternatives

If OCI is unavailable, evaluate alternatives against the full requirement set. Do not select a host just because it advertises a free tier.

A production candidate must support:
- Secure FastAPI hosting.
- PostgreSQL + pgvector or a portable compatible database arrangement.
- Persistent storage.
- Background workers and scheduled jobs.
- WebSockets/voice requirements.
- Private networking/secrets.
- Automated backups.
- Independent restore.
- Adequate resource and bandwidth limits.
- ₹0 operation without trial-credit dependence.
- Acceptable privacy and terms.

If no candidate passes, remain local/private beta.

### Containers and network

- Pin dependency versions.
- Use non-root containers.
- Keep database private.
- Expose only required ports.
- Use TLS.
- Harden SSH and use keys.
- Apply security updates.
- Keep secrets out of images and logs.
- Use health checks and resource limits.
- Avoid unnecessary services.

### Background job queue

Avoid assuming paid Redis/Celery or an always-on paid worker. Evaluate a PostgreSQL-backed queue or another verified free approach.

If using a database-backed queue, implement:
- Atomic job claim.
- Idempotency.
- Bounded retries with backoff.
- Stale-job recovery.
- Concurrency and priority limits.
- Dead-letter/failure visibility.
- Cancellation where safe.
- Queue health metrics.

Workers must be portable and must not rely on fake keepalive traffic. Scheduled maintenance is permitted but does not guarantee exemption from provider reclamation.

### Database and storage portability

- Use standard PostgreSQL features where possible.
- Keep pgvector usage documented and portable.
- Avoid vendor-specific lock-in without a written reason.
- Use migrations.
- Keep file storage behind an adapter.
- Use S3-compatible abstractions only where justified.
- Maintain a documented export and migration path.

### Backups

Backups must be:
- Automated.
- Encrypted before upload.
- Stored off-instance.
- Independent of the primary OCI account where possible.
- Integrity-checked.
- Retained according to policy.
- Restorable without access to the original OCI account.
- Coordinated across database and files with a manifest/snapshot strategy.

Research independent free destinations and verify current quotas, retention, upload automation restrictions, terms, and recovery access. Do not assume a second account or provider is independent if it shares the same failure domain.

Every release candidate must pass a restore drill:
1. Create a consistent database and file backup.
2. Verify integrity.
3. Restore into an isolated environment.
4. Verify schema and migrations.
5. Verify file references and document retrieval.
6. Apply deletion ledger.
7. Run application and security smoke tests.
8. Record actual recovery time and data-loss window.

Do not claim a backup is valid until restoration has been tested.

### Deployment and rollback

- Versioned Docker images.
- Pinned dependencies.
- Alembic migrations.
- Pre-deployment backup.
- Health checks.
- Safe rollback plan.
- Rollback must not overwrite newer user data.
- Migration reversibility or forward-recovery strategy documented.
- No destructive production migration without explicit approval.

### No high-availability claims

A single VM is not high availability. Clearly document single-instance risks, maintenance windows, and recovery limitations. Do not imply enterprise-grade uptime.

---

## 19. PWA, browser behavior, offline mode, and notifications

### Installable PWA

Support:
- Web app manifest.
- Icons.
- Splash/install behavior where supported.
- Standalone display.
- Update handling.
- Platform-specific install guidance.
- Graceful fallback when installation is unavailable.

### Offline behavior

Provide:
- Offline app shell.
- Eligible non-sensitive cached content.
- Draft preservation where safe.
- Safe local queueing only for actions that can be reconciled.
- Conflict-safe synchronization.
- Clear indication that server AI, voice, job refresh, and other online functions are unavailable offline.

Never cache:
- Raw audio.
- Authentication secrets.
- Sensitive content without a justified, documented policy.

Define local data classification, expiry, logout cleanup, and shared-device isolation.

### Microphone and browser lifecycle

- Ask permission only when the user starts a voice feature.
- Show permission status.
- Explain denial/revocation recovery.
- Detect visibility/background suspension where possible.
- Preserve confirmed state.
- Require explicit resume after suspension.
- Never promise background microphone capture.

### Notifications

Support in-app notifications and browser notifications where supported and permission is granted.

Categories may include:
- Interview/session recovery.
- Learning task reminders.
- Roadmap updates.
- Important account/security notices.
- System incidents affecting the user's work.

Provide:
- Category controls.
- Quiet hours.
- Privacy-aware message content.
- Delivery status.
- Graceful fallback to in-app notifications.

Do not assume a paid push provider or guaranteed background delivery.

### Updates

- Notify users of important updates.
- Do not interrupt an active interview.
- Preserve drafts and active workflow state.
- Coordinate service worker and backend compatibility.
- Support safe refresh/update after the session.

---

## 20. Data model and API design expectations

Claude Code must derive the final schema from the repository audit and this specification. At minimum, evaluate entities for:

- User.
- Auth identity/provider.
- Session/device.
- User settings and consent.
- Profile and profile version.
- Education.
- Skill and skill evidence.
- Experience.
- Project.
- Certification.
- Resume and resume version.
- Resume extraction job.
- Career goal.
- Role catalogue/version.
- Job source and source run.
- Job and job status history.
- Job feedback.
- Match result and formula version.
- Roadmap and roadmap version.
- Roadmap task and task progress.
- Interview plan.
- Interview session and state events.
- Interview question and answer.
- Transcript segments.
- Evaluation rubric/version.
- Interview report and reassessment.
- Communication assessment.
- Learning document and document version.
- Ingestion job/status.
- Document chunk and embedding.
- Learning conversation and message.
- Quiz, question, attempt, and result.
- Graph checkpoint reference.
- Background job and job event.
- Provider registry and provider usage/quota record.
- Email delivery event.
- Admin role and permission.
- Admin audit event.
- Security event.
- User export job.
- Deletion request and deletion ledger.
- Backup manifest and restore drill.
- Feedback/support issue.
- Feature status/incident.

Use:
- UUIDs or another safe non-sequential identifier strategy for externally exposed records.
- Foreign keys and constraints.
- Explicit ownership.
- Created/updated timestamps.
- Soft deletion only where required by a documented workflow; do not use it as a substitute for deletion.
- Versioning for formulas, rubrics, role catalogue, and roadmaps.
- Idempotency keys for retryable operations.
- Indexes based on measured access patterns.
- Database transactions for multi-record state changes.

API requirements:
- Versioned API routes.
- Consistent response/error envelopes.
- Pydantic request and response models.
- Pagination and bounded query sizes.
- Rate limits.
- Authorization and ownership checks.
- Idempotency for relevant writes.
- Safe request correlation IDs.
- OpenAPI documentation.
- WebSocket authentication and authorization.
- WebSocket event schema/versioning.
- No secrets in responses.

Do not create every possible table before validating the workflows. Build schema incrementally with migrations and tests.

---

## 21. Testing, quality, and observability

### Test layers

1. Unit tests for deterministic functions.
2. API integration tests.
3. Database and migration tests.
4. Authentication and authorization tests.
5. Agent graph contract tests.
6. LLM evaluation tests using non-sensitive fixtures.
7. RAG retrieval and citation tests.
8. WebSocket and interview state-machine tests.
9. Provider adapter contract tests with mocked providers.
10. Frontend interaction and accessibility tests.
11. Responsive visual regression tests.
12. Performance/resource tests.
13. Security tests.
14. Backup and restore drills.
15. End-to-end user journeys.

### Required regression scenarios

- User A cannot access User B's profile, resume, file, interview, transcript, report, learning document, or export.
- A resume extraction conflict never overwrites a confirmed fact.
- An AI-proposed skill never becomes confirmed without approval.
- A hard job eligibility mismatch cannot be offset by a match score.
- The same score inputs and formula version produce the same score.
- A closed/unknown job is not labelled active without evidence.
- A job source failure does not fabricate listings.
- A strict interview does not reveal hints.
- Skipped questions are not marked wrong.
- Network failure does not reduce interview score.
- Pause/resume does not finalize an answer.
- Browser reload does not auto-enable the microphone.
- Duplicate WebSocket events do not duplicate questions, answers, or state transitions.
- A technical answer's score is not inflated by fluent speech.
- Accent/personality/psychological inference is not used.
- RAG answers cite only selected documents.
- RAG abstains when selected documents do not support an answer.
- Conflicting documents are shown as conflicting.
- Prompt injection in a document cannot execute tools or override system policy.
- Document deletion removes vectors/chunks/caches as required.
- Code execution cannot occur unless the secure executor is explicitly enabled and passes tests.
- Provider outage preserves state and does not invoke a paid provider.
- Provider kill switch stops new calls.
- Email retries do not create duplicate messages.
- Backup restore works without the original VM/account.
- Deletion ledger is applied after restore.
- Admin permissions are enforced server-side and audited.

### Quality gates

- Linting and formatting.
- Static typing where applicable.
- Dependency audit.
- Secret scan.
- Container scan.
- Migration tests.
- Test coverage focused on critical logic, not vanity percentages.
- Performance budgets for mobile.
- Accessibility checks.
- Manual verification on Windows and Android.
- Release checklist signed off by the developer.

Do not report tests as passed unless they were actually run. Clearly distinguish:
- Passed.
- Failed.
- Not run.
- Blocked by unavailable external service.
- Manually verified.

### Performance and resource budgets

Establish measured budgets after the baseline audit. Prioritize:
- Fast initial page load.
- Small frontend payload.
- Low memory usage on Android.
- Bounded document processing.
- Bounded worker concurrency.
- Efficient database connections.
- Graceful behavior on low bandwidth.
- No unnecessary polling.
- No unbounded retries or queues.

Do not claim performance targets without measurements.

---

## 22. Repository and developer workflow

### Repository audit

Before implementation:
- Inspect the repository tree.
- Read README and existing project instructions.
- Inspect dependency manifests and lockfiles.
- Inspect environment templates, never print secrets.
- Inspect database schema and migrations.
- Inspect current tests and run baseline tests.
- Inspect Git status and branch.
- Identify untracked and user-created files.
- Identify existing working features.
- Identify outdated or conflicting docs.

Do not delete user work.

### Branches and commits

- Use feature branches for meaningful work.
- Keep commits focused and descriptive.
- Do not rewrite shared history.
- Review diffs before committing.
- Keep generated artifacts and secrets out of Git.
- Add `.env.example` with placeholders only.

### Milestone checklist

Maintain a persistent implementation checklist, such as `docs/IMPLEMENTATION_STATUS.md`, with:
- Milestone.
- Scope.
- Status.
- Files changed.
- Tests run.
- Results.
- Known issues.
- Evidence/manual verification.
- Next step.

Maintain:
- `docs/ARCHITECTURE.md`
- `docs/DECISIONS.md`
- `docs/SECURITY.md`
- `docs/PRIVACY_AND_RETENTION.md`
- `docs/API.md` or generated API documentation
- `docs/DATABASE.md`
- `docs/OPERATIONS.md`
- `docs/BACKUP_RESTORE.md`
- `docs/TESTING.md`
- `docs/IMPLEMENTATION_STATUS.md`

Keep these synchronized with the code.

### Approval checkpoints

Get explicit developer approval before:
- Replacing the approved architecture.
- Introducing a paid service or paid fallback.
- Sending private user data to a new external provider.
- Enabling code execution.
- Using a new job source/method not verified as permitted.
- Destructive migrations or data deletion.
- Public production deployment.
- Major scope expansion.

Claude Code cannot self-approve production readiness.

---

## 23. Incremental implementation phases

The following phases are internal development milestones. They do not authorize a partial public release. All planned V1 features must be complete and polished before public launch.

### Phase 0 — Repository audit and foundation

Deliver:
- Repository audit.
- Architecture and decision records.
- Local setup.
- Python 3.12 environment.
- FastAPI skeleton.
- Vanilla HTML/CSS/JS foundation.
- PostgreSQL + pgvector local development path.
- Configuration and secret handling.
- Logging, health checks, test harness.
- Minimal responsive design system.
- CI checks where practical.

Exit criteria:
- Clean reproducible local setup.
- Baseline tests documented.
- No secrets committed.
- Architecture approved.
- Windows setup documented.

### Phase 1 — Text-first vertical slice

Deliver:
- Registration/login and secure sessions.
- Onboarding.
- Manual profile and resume upload/extraction/review.
- Confirmed profile persistence and provenance.
- Career goals.
- Career Intelligence foundation.
- Permitted job source framework and source registry.
- Deterministic eligibility and match scoring.
- Text interview planning and runtime.
- Interview state machine.
- Evaluation and report.
- User-controlled profile/skill updates.

Exit criteria:
- A user can register, build/review a profile, explore supported career matches, plan and complete a text interview, and view an evidence-based report.
- Ownership, validation, and deterministic scoring tests pass.
- No fake jobs or scores.
- No public deployment.

### Phase 2 — Voice interview and communication

Deliver:
- Provider research and approved registry.
- STT/TTS adapters.
- Microphone consent and readiness check.
- Voice/text switching.
- WebSocket session events.
- Interruptible AI speech.
- Pause/resume and recovery.
- Transcript confidence and correction.
- Communication metrics and separate coaching.
- Provider quota controls and safe degradation.

Exit criteria:
- Verified voice flows on supported Windows and Android browsers.
- Network/pause/reload regression tests pass.
- No raw audio retention.
- Text fallback works when voice services fail.
- No paid provider fallback.

### Phase 3 — RAG Learning Hub

Deliver:
- Secure document upload.
- Ingestion pipeline.
- Chunking and embeddings.
- PostgreSQL + pgvector retrieval.
- Selected-document grounding.
- Clickable citations.
- Abstention and conflict handling.
- Summaries and quizzes.
- History and weak-topic tracking.
- Prompt-injection defenses.
- Deletion propagation.

Exit criteria:
- Retrieval/citation tests pass.
- Cross-user isolation passes.
- Unsupported questions are declined.
- Conflicting sources are surfaced.
- Document deletion is verified end-to-end.

### Phase 4 — Career roadmaps, progress, and admin

Deliver:
- Multiple career goals and role branches.
- Evidence-based adaptive roadmaps.
- Task scheduling and progress.
- Learning-to-roadmap links.
- Progress analytics.
- Admin Console.
- User/provider/source/security/system-health operations.
- Role-based admin permissions.
- Feedback and issue management.

Exit criteria:
- Roadmap changes require approval.
- Progress does not misrepresent learning as professional proficiency.
- Admin permissions and audit tests pass.
- Private user content is not exposed by default.

### Phase 5 — Full integration, PWA, security, reliability

Deliver:
- Complete end-to-end user flows.
- PWA install/update behavior.
- Offline shell and safe draft preservation.
- Notifications where supported.
- Performance optimization.
- Accessibility review.
- Security testing.
- Incident workflows.
- Data export and deletion.
- Retention enforcement.
- Independent backup destination.
- Automated backup and verified restore drills.
- Deployment automation and rollback.
- Windows and Android regression.
- Documentation and support diagnostics.

Exit criteria:
- All V1 requirements implemented.
- No critical/high unresolved security issue.
- All critical acceptance tests pass.
- Backup restore and deletion-ledger tests pass.
- Provider and source registries are verified.
- ₹0 operating plan is evidenced.
- Developer signs off.

### Phase 6 — Release candidate and public deployment

Only after Phase 5 passes:
- Freeze scope.
- Run full regression suite.
- Re-verify external provider terms and quotas.
- Re-verify hosting eligibility and cost.
- Verify TLS, DNS, secrets, firewall, backups, monitoring, and restore.
- Run a clean deployment rehearsal.
- Verify rollback.
- Run a private beta if approved.
- Resolve beta-blocking issues.
- Obtain explicit developer approval.
- Deploy publicly only when every gate passes.

**No partial public launch.** Do not expose a product that contains unfinished core features, fake placeholders, nonfunctional navigation, or unverified privacy/security claims.

---

## 24. Acceptance criteria for V1

The product is not ready merely because it starts.

### User experience
- Five primary navigation destinations only.
- Responsive, accessible, concise UI.
- All core features and statuses discoverable.
- Dark/light/system themes.
- Onboarding can be completed with or without a resume.
- No fake sample data.
- Clear loading, empty, error, and recovery states.

### Profile and career
- Multiple resume versions and target roles.
- Review-before-save extraction.
- Evidence/provenance for profile facts.
- Confirmed skill updates only.
- Explainable deterministic match score and eligibility.
- Job freshness/status evidence.
- Permitted source adapters only.
- Multiple goals and approval-based roadmaps.

### Interview
- HR, technical, project, behavioral, mixed, and custom topics.
- Text mode works independently.
- Voice mode works only with approved providers and consent.
- Pause/resume/recovery works.
- Network failure is not penalized.
- Strict mode gives no hints.
- Reports show evidence and uncertainty.
- Communication dimensions remain separate from technical correctness.
- No accent/personality/psychological scoring.

### Learning Hub
- Supported formats ingest successfully.
- Selected-document-only answers.
- Clickable citations.
- Abstention on unsupported content.
- Conflict handling.
- Quizzes and history.
- Per-user isolation.
- Prompt-injection controls.
- Full deletion propagation.

### Security and privacy
- Auth/session/CSRF/rate-limit tests pass.
- Object ownership tests pass.
- Upload and injection tests pass.
- Secrets are protected.
- Data export/deletion works.
- Retention policies are implemented.
- Provider disclosures are accurate.
- Admin access is least-privilege and audited.

### Operations
- ₹0 plan is verified, not assumed.
- No paid fallback exists.
- Provider quotas and kill switches work.
- Job sources are permitted and documented.
- Workers are bounded and recoverable.
- Independent encrypted backups exist.
- Restore works without original account/VM.
- Deletion ledger is applied after restore.
- Deployment rollback is tested.
- Windows and Android acceptance passes.

---

## 25. Decisions requiring live verification before implementation or release

These are verification tasks, not permission to guess. Keep a dated decision record for each.

1. **OCI eligibility and capacity:** Confirm actual Always Free account eligibility, current capacity, regional availability, storage limits, and any verification requirements using official documentation and account state. Never upgrade to PAYG.
2. **Database hosting:** Compare local/VM PostgreSQL+pgvector and any genuinely free managed alternative against persistence, backups, extensions, security, and limits.
3. **Independent backup destination:** Compare free destinations, account independence, retention, automation terms, quotas, and restore accessibility. Encrypt before upload.
4. **LLM providers:** Verify free quotas, model availability, Hindi/Hinglish quality, tool/structured output, privacy, and current terms.
5. **Embedding providers:** Verify free capacity, dimensions, language quality, retention, and compatibility with pgvector.
6. **STT providers:** Benchmark Hindi, English, Hinglish, code-switching, streaming, latency, accuracy, and privacy.
7. **TTS providers:** Verify language/voice quality, streaming, interruption behavior, quotas, and privacy.
8. **Email provider:** Verify free sending limits, sender/domain requirements, deliverability, terms, and privacy. Local testing must work without production credentials.
9. **Job sources:** Verify official APIs/feeds, terms, permitted methods, rate limits, and freshness for every adapter.
10. **Code execution:** Keep disabled until isolation, resource limits, abuse controls, security tests, free capacity, and terms all pass.
11. **Browser support:** Verify WebSocket, microphone, audio, PWA, storage, and notification behavior on supported Windows and Android browsers.
12. **Legal/privacy review:** Confirm final privacy notice, consent, retention, deletion, external provider disclosures, and applicable Indian legal requirements before public launch.

For each decision record:
- Question and product need.
- Options evaluated.
- Official evidence URLs.
- Evidence date.
- Free-tier constraints.
- Privacy/security review.
- Test results.
- Decision and rationale.
- Known limitations.
- Revisit trigger/date.

Do not treat an unverified service as available merely because it appears in a search result or a vendor's pricing page.

---

## 26. Definition of done

A feature is done only when:
- The user journey is implemented end-to-end.
- UI is concise, responsive, and accessible.
- Backend validation and authorization exist.
- Persistence and ownership are correct.
- Loading, empty, failure, retry, and recovery states exist.
- Relevant tests pass.
- Security and privacy implications are reviewed.
- Observability is adequate without leaking private content.
- Documentation is updated.
- Manual verification is recorded on relevant devices.
- The feature does not introduce paid dependencies or unapproved data sharing.
- No placeholder or fake capability remains.

A phase is done only when all its exit criteria pass. V1 is done only when every phase, acceptance criterion, security check, backup/restore drill, and explicit developer release approval is complete.

---

## 27. Final instruction

Build ULTRON AI as a reliable, privacy-conscious, evidence-driven product, not as a collection of flashy AI demos.

Prioritize correctness, recovery, explainability, and a clean user experience over unnecessary complexity. Keep the frontend lightweight with HTML5, CSS3, and modular Vanilla JavaScript. Keep deterministic business rules out of LLM control. Keep user data under user control. Keep all default operation within a verified ₹0 budget.

**Develop locally in verified phases. Do not publicly deploy to OCI or any other host until the complete V1 product passes every final acceptance, security, backup/restore, and release check.**
