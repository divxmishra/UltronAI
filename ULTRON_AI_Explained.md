# ULTRON AI
## Product, Architecture, Workflow, and Technology Explained

**Document type:** Product and engineering explainer  
**Product:** ULTRON AI  
**Audience:** Product owners, developers, reviewers, contributors, and future collaborators  
**Status:** Explanatory companion to `CLAUDE.md`  
**Date:** 15 December 2026

---

# 1. What is ULTRON AI?

ULTRON AI is an **AI-powered Career, Learning, and Real-Time Interview Intelligence Platform**.

It brings several parts of career preparation into one connected workspace. A user can build a trusted career profile, understand which roles fit their current skills, discover relevant opportunities in India, create a learning roadmap, practise realistic interviews through voice or text, receive evidence-based feedback, and learn from their own documents through a grounded AI assistant.

The central idea is simple:

> ULTRON AI should help a person understand where they are, where they want to go, what evidence supports that assessment, and what practical step to take next.

It is not just a chatbot, resume parser, job board, or mock-interview app. It connects those capabilities into a continuous career-development workflow.

## The product in one picture

```mermaid
flowchart TD
    U[Student / Job Seeker / Working Professional] --> P[Career Profile]
    P --> C[Career Intelligence]
    P --> I[Interview Studio]
    P --> L[Learning Hub]
    C --> R[Career Roadmap]
    I --> E[Interview Evaluation]
    L --> R
    E --> R
    R --> G[Progress and Skill Development]
    G --> P
    G --> C
```

The user remains in control. ULTRON can suggest profile updates, skills, career directions, and roadmap changes, but it must not silently convert an AI guess into a confirmed fact.

## Who is it for?

ULTRON AI is designed for:
- Students exploring their first career direction.
- Fresh graduates preparing for entry-level opportunities.
- Job seekers changing roles or returning to the job market.
- Working professionals preparing for a promotion or career transition.
- People who want to improve interview performance and communication.
- Learners who want to study from their own notes, PDFs, presentations, and documents.

There is no degree, college, graduation-year, or experience-level gate. The initial job market scope is India.

## What makes it different?

| Typical standalone tool | ULTRON AI's connected approach |
|---|---|
| Resume parser | Builds a reviewable profile with evidence and provenance |
| Job listing site | Explains eligibility, fit, missing skills, and job freshness |
| Generic course list | Builds a roadmap around goals, gaps, and available time |
| Fixed mock interview | Adapts questions and follow-ups to the role and answers |
| Generic AI feedback | Separates technical correctness, reasoning, and communication |
| General chatbot | Answers Learning Hub questions from user-selected documents with citations |
| Isolated progress tracker | Connects learning, interview results, skills, and career goals |

---

# 2. The main product areas

ULTRON AI has exactly five primary user-facing destinations.

```mermaid
flowchart TB
    D[Dashboard]
    C[Career Intelligence]
    I[Interview Studio]
    L[Learning Hub]
    P[Progress]
    D <--> C
    D <--> I
    D <--> L
    D <--> P
    C <--> I
    C <--> L
    I <--> L
    P <--> C
    P <--> I
    P <--> L
```

## 2.1 Dashboard

The Dashboard is the user's starting point. It should answer:

- What is my current primary career goal?
- What is the most useful next action?
- Are there relevant career matches?
- Do I have an unfinished or interrupted interview?
- What learning activity is in progress?
- Is anything waiting for my approval?

The Dashboard uses genuine user data. It must not display fabricated job counts, fake scores, or placeholder activity as if it were real.

## 2.2 Career Intelligence

Career Intelligence connects the user's confirmed profile to the Indian job market.

It helps the user:
- Explore suitable roles.
- Understand job eligibility.
- Compare their skills with role requirements.
- See missing and transferable skills.
- Review job source and freshness information.
- Save jobs and manually track application status.
- Create multiple career goals, with one primary goal.

It does not apply to jobs or send recruiter messages automatically.

## 2.3 Interview Studio

Interview Studio provides realistic interview practice in text or voice.

It supports:
- HR interviews.
- Technical interviews.
- Project-based interviews.
- Behavioral interviews.
- Mixed interviews.
- Custom topics.

The default is strict interviewer mode. The AI asks questions and follows up, but does not reveal hints during the interview. Coaching and detailed feedback happen after the session or in a separate practice mode.

## 2.4 Learning Hub

The Learning Hub is a document-grounded learning assistant.

Users can upload supported files, select the documents relevant to a question, and ask for:
- Explanations.
- Summaries.
- Topic breakdowns.
- Quizzes.
- Weak-topic practice.

Answers must be supported by the selected documents. Citations should open the relevant page, passage, or section. If the selected documents do not contain enough evidence, the assistant must say so instead of inventing an answer.

## 2.5 Progress

Progress connects the user's activity to their goals.

It can show:
- Roadmap completion.
- Learning activity.
- Interview practice history.
- Skill evidence and confirmed changes.
- Progress across multiple career goals.
- Trends between comparable interview sessions.

Completing a course or quiz is not automatically proof of professional skill. ULTRON must distinguish learning activity from demonstrated proficiency and confirmed profile skills.

---

# 3. The complete user journey

The user journey starts with account creation and continues through profile building, career exploration, learning, interview practice, and improvement.

```mermaid
flowchart TD
    A[Landing Page] --> B[Register or Sign In]
    B --> C[Guided Onboarding]
    C --> D{Resume available?}
    D -->|Yes| E[Upload and Extract Resume]
    D -->|No| F[Build Profile Manually]
    E --> G[Review Fields, Conflicts and Missing Data]
    G --> H[User Confirms Profile]
    F --> H
    H --> I[Choose Career Goals and Preferences]
    I --> J[Personalized Dashboard]
    J --> K[Career Intelligence]
    J --> L[Interview Studio]
    J --> M[Learning Hub]
    K --> N[Review Role Fit and Skill Gaps]
    N --> O[Create or Update Roadmap]
    L --> P[Complete Interview]
    P --> Q[Review Evidence-Based Report]
    M --> R[Study Selected Documents and Take Quizzes]
    Q --> S[Review Suggested Improvements]
    R --> S
    O --> S
    S --> T[User Approves Relevant Profile or Roadmap Changes]
    T --> J
```

## Step-by-step explanation

### Step 1: Account creation

The user registers using Google sign-in or email and password. Secure sessions, email verification for sensitive actions, password reset, and abuse protection are part of the authentication system.

### Step 2: Onboarding

The user chooses either:
- Resume upload, or
- Manual profile creation.

Resume upload is recommended but never mandatory.

### Step 3: Profile review

ULTRON extracts relevant information from the resume and presents it for review. The user can correct, accept, or reject each proposed field.

The platform must distinguish user-declared information from document-supported information. An uploaded document is not automatically an independently verified qualification.

### Step 4: Career goals

The user can choose several target roles and designate one as the primary goal. They can also select preferred locations, work modes, and relocation preferences.

### Step 5: Personalized dashboard

The Dashboard shows the next useful action based on actual profile and activity data.

### Step 6: Career exploration

Career Intelligence compares the confirmed profile with permitted job sources and a structured role catalogue. It explains eligibility separately from the match score.

### Step 7: Learning and roadmap

ULTRON identifies skill gaps and proposes a roadmap. The user can review tasks, resources, estimated time, prerequisites, and deliverables.

### Step 8: Interview practice

The user selects a target role, interview type, difficulty, duration, language, and voice/text mode. The interview can adapt to the user's answers while staying within configured limits.

### Step 9: Feedback

The user receives a report with question-level evidence, technical assessment, reasoning, and communication feedback. Uncertain evidence is labelled as uncertain.

### Step 10: Continuous improvement

The user decides whether to accept proposed profile or roadmap changes. Confirmed changes can influence future role matches and interview preparation.

---

# 4. System architecture

ULTRON AI uses a **modular monolith** architecture for its initial versions. This means the product is one main backend application with clearly separated modules, rather than many independently deployed microservices.

This approach reduces deployment complexity and operational cost while keeping the code organized enough to evolve.

## High-level architecture

```mermaid
flowchart TB
    subgraph Client["Client Layer"]
        WEB[HTML5 + CSS3 + Vanilla JavaScript]
        PWA[Installable PWA]
        BROWSER[Browser APIs: Microphone, Audio, Storage, Notifications]
        WEB <--> PWA
        WEB <--> BROWSER
    end

    subgraph Edge["Application Entry"]
        PROXY[HTTPS Reverse Proxy]
        API[FastAPI Application]
        WS[WebSocket Endpoints]
    end

    subgraph App["Application Modules"]
        AUTH[Authentication and User Access]
        PROFILE[Profile and Resume]
        CAREER[Career Intelligence]
        INTERVIEW[Interview Planning and Runtime]
        EVAL[Evaluation and Communication]
        LEARN[Learning and RAG]
        PROGRESS[Roadmap and Progress]
        ADMIN[Admin Operations]
    end

    subgraph AI["Agent and AI Layer"]
        SUP[LangGraph Supervisor]
        AGENTS[Specialist Graph Workflows]
        ROUTER[Provider and Quota Router]
        LLM[Approved LLM Adapters]
        EMB[Approved Embedding Adapters]
        STT[Approved STT Adapters]
        TTS[Approved TTS Adapters]
    end

    subgraph Data["Data and Background Work"]
        PG[(PostgreSQL)]
        VECTOR[(pgvector)]
        FILES[(Private File Storage)]
        CHECKPOINT[(LangGraph Checkpoints)]
        QUEUE[Background Job Queue]
        WORKERS[Background Workers]
    end

    subgraph External["Controlled External Integrations"]
        JOBS[Permitted Job Sources]
        EMAIL[Approved Email Provider]
        BACKUP[Independent Encrypted Backup]
    end

    WEB --> PROXY
    PROXY --> API
    PROXY --> WS
    API --> AUTH
    API --> PROFILE
    API --> CAREER
    API --> INTERVIEW
    API --> EVAL
    API --> LEARN
    API --> PROGRESS
    API --> ADMIN
    WS --> INTERVIEW

    PROFILE --> SUP
    CAREER --> SUP
    INTERVIEW --> SUP
    EVAL --> SUP
    LEARN --> SUP
    PROGRESS --> SUP
    SUP --> AGENTS
    AGENTS --> ROUTER
    ROUTER --> LLM
    ROUTER --> EMB
    ROUTER --> STT
    ROUTER --> TTS

    AUTH --> PG
    PROFILE --> PG
    CAREER --> PG
    INTERVIEW --> PG
    EVAL --> PG
    LEARN --> PG
    PROGRESS --> PG
    ADMIN --> PG
    LEARN --> VECTOR
    LEARN --> FILES
    SUP --> CHECKPOINT
    API --> QUEUE
    QUEUE --> WORKERS
    WORKERS --> PG
    WORKERS --> FILES
    CAREER --> JOBS
    AUTH --> EMAIL
    PG --> BACKUP
    FILES --> BACKUP
```

## Architecture layers explained

### 4.1 Client layer

The frontend is deliberately lightweight:
- HTML5 for semantic page structure.
- CSS3 for responsive layouts and design tokens.
- Modular Vanilla JavaScript for interactions and API communication.
- PWA features for installation and selected offline behavior.

There is no React, Vite, Next.js, or frontend compilation requirement. The browser talks to FastAPI through HTTPS APIs and WebSockets.

### 4.2 Application entry layer

A reverse proxy such as Nginx or Caddy handles HTTPS and forwards requests to FastAPI.

FastAPI provides:
- Authentication and account endpoints.
- Profile and resume APIs.
- Career and job APIs.
- Interview APIs.
- Learning and document APIs.
- Progress APIs.
- Admin APIs.
- WebSocket endpoints for real-time interview events.

The reverse proxy and hosting choice must be verified before production.

### 4.3 Application modules

The modules separate business responsibilities while remaining inside one application:
- Profile and Resume.
- Career Intelligence.
- Interview Planner and Runtime.
- Interview Evaluation.
- Communication Coach.
- Learning/RAG.
- Progress and Roadmaps.
- Admin Operations.

A module should have clear ownership of its logic, schemas, tests, and API boundaries.

### 4.4 Agent layer

LangGraph coordinates workflows. The supervisor routes a task to the relevant specialist workflow.

The specialist responsibilities are logical modules, not necessarily separate deployed AI models or microservices.

### 4.5 Data layer

PostgreSQL stores durable application records. pgvector stores vector embeddings for semantic retrieval. Private file storage holds original uploaded documents and other user-owned files.

LangGraph checkpoints support resumable workflows, but they are not a replacement for the durable application database.

### 4.6 Background work

Long-running work should not block a normal API request. Examples:
- Resume parsing.
- Document extraction.
- Chunking and embedding.
- Document indexing.
- Scheduled job-source refreshes.
- Backup tasks.
- Other bounded processing tasks.

Workers must have bounded concurrency, idempotency, retries, and observable failure states.

### 4.7 External integrations

External services are accessed through adapters. An integration is enabled only after its current documentation, terms, privacy, free limits, and reliability have been checked.

No external provider is assumed to be free forever. No paid fallback is permitted.

---

# 5. Agentic AI architecture

ULTRON AI uses a supervisor-and-specialist workflow pattern.

The supervisor identifies the requested task and routes it to the appropriate specialist graph. Specialist workflows can use tools and approved model adapters, but deterministic backend code remains authoritative for permissions, calculations, validation, and state changes.

## Supervisor and specialist workflows

```mermaid
flowchart TD
    USER[User Request or Product Event] --> VALIDATE[Backend Validation and Authorization]
    VALIDATE --> SUP[LangGraph Supervisor]
    SUP --> PROFILE[Profile / Resume Agent]
    SUP --> CAREER[Career Intelligence Agent]
    SUP --> PLAN[Interview Planner Agent]
    SUP --> RUNTIME[Interview Runtime Agent]
    SUP --> EVALUATE[Interview Evaluation Agent]
    SUP --> COACH[Communication Coach Agent]
    SUP --> LEARN[Learning / RAG Agent]
    SUP --> PROGRESS[Progress Agent]

    PROFILE --> RESULT[Typed Proposed Result]
    CAREER --> RESULT
    PLAN --> RESULT
    RUNTIME --> RESULT
    EVALUATE --> RESULT
    COACH --> RESULT
    LEARN --> RESULT
    PROGRESS --> RESULT

    RESULT --> CHECK[Backend Validation and Policy Checks]
    CHECK -->|Informational result| SAVE[Persist Allowed Result]
    CHECK -->|Consequential change| APPROVAL[User Review and Approval]
    APPROVAL -->|Approved| SAVE
    APPROVAL -->|Rejected or Edited| REVISE[Keep Existing Confirmed State]
    SAVE --> RESPONSE[Return Result to User]
```

## The eight specialist responsibilities

| Specialist | Main responsibility |
|---|---|
| Profile/Resume | Extract, normalize, compare, and propose profile facts |
| Career Intelligence | Explain role fit, job eligibility, and skill gaps |
| Interview Planner | Build a role-specific interview plan |
| Interview Runtime | Manage questions, follow-ups, and session context |
| Interview Evaluation | Evaluate answers against versioned rubrics |
| Communication Coach | Assess observable communication behavior |
| Learning/RAG | Retrieve and explain selected document content |
| Progress | Summarize progress and propose roadmap adjustments |

## What makes it agentic?

The system is agentic because it can:
- Route tasks to specialized workflows.
- Maintain workflow state.
- Use approved tools.
- Break a request into steps.
- Adapt interview questions based on answers.
- Retrieve relevant evidence.
- Produce structured proposals.
- Resume interrupted workflows.

However, it is not an unrestricted autonomous agent. The backend controls permissions, and users approve consequential changes.

## Deterministic code versus AI

This separation is critical.

| Deterministic backend owns | AI workflows assist with |
|---|---|
| Authentication and authorization | Natural-language explanations |
| User ownership checks | Resume field extraction |
| Eligibility rules | Role and skill interpretation |
| Match-score arithmetic | Evidence summaries |
| Quotas and limits | Interview question generation |
| Interview state transitions | Adaptive follow-up selection |
| Data validation | Feedback wording |
| Approval enforcement | Roadmap proposals |
| Deletion and retention enforcement | Document-grounded explanations |

AI must never decide that a user has permission to access a record, override a hard eligibility rule, or silently update a confirmed profile.

---

# 6. Core workflow: profile and resume

The profile is the foundation for career matching, interview personalization, and roadmap generation.

```mermaid
flowchart TD
    A[Upload Resume or Enter Manually] --> B[Validate Input]
    B --> C[Extract Fields]
    C --> D[Normalize Data]
    D --> E[Compare with Existing Profile]
    E --> F{Missing, Uncertain, or Conflicting?}
    F -->|Yes| G[Show Evidence and Ask User]
    F -->|No| H[Show Review Summary]
    G --> H
    H --> I{User Decision}
    I -->|Accept| J[Save Confirmed Fact]
    I -->|Edit| K[Save User-Corrected Fact]
    I -->|Reject| L[Keep Existing Confirmed Data]
    J --> M[Version Profile and Provenance]
    K --> M
    L --> M
    M --> N[Recalculate Affected Matches and Gaps]
    N --> O[Propose Roadmap Changes]
```

### Important behavior

- Multiple resume versions are supported.
- One master profile is maintained.
- The user can assign a preferred resume to each target role.
- Every extracted fact has provenance.
- Conflicts are shown, not silently resolved.
- Skill levels are not inflated based on a single mention.
- Deleting a resume removes facts derived exclusively from it, while independently confirmed facts remain unless separately deleted.

---

# 7. Core workflow: Career Intelligence

Career Intelligence uses a deterministic eligibility engine, a deterministic match engine, and an AI explanation layer.

```mermaid
flowchart TD
    A[Confirmed User Profile] --> B[Select Career Goal]
    C[Permitted Job Sources] --> D[Normalize Job Records]
    D --> E[Deduplicate and Verify Freshness]
    E --> F[Structured Role and Skill Catalogue]
    B --> G[Eligibility Engine]
    E --> G
    F --> G
    G --> H{Hard Eligibility}
    H -->|Mismatch| I[Show Ineligible with Evidence]
    H -->|Pass or Unknown| J[Weighted Match Engine]
    J --> K[Score 0 to 100]
    K --> L[AI Explanation Layer]
    L --> M[Matched Skills, Gaps, Evidence, Next Steps]
    M --> N[User Feedback and Saved Job Status]
```

### Three separate questions

1. **Is the user eligible?**  
   This is a deterministic check of hard requirements. A strong skills score cannot cancel a hard eligibility mismatch.

2. **How closely does the role match?**  
   This is a deterministic, versioned score from 0 to 100 using visible role-specific weights.

3. **What should the user do next?**  
   AI can explain transferable skills, missing evidence, and possible preparation steps.

### Job freshness

Every job should retain:
- Original source.
- Source URL or identifier.
- Posting timestamp where available.
- Last verification timestamp.
- Active, closed, expired, or unknown status.

A listing must not be called active if its status is uncertain. Only permitted source integrations may be used. ULTRON does not bypass CAPTCHA, logins, anti-bot controls, or source restrictions.

---

# 8. Core workflow: Interview Studio

The interview process has a planning stage, a live session stage, and a separate evaluation stage.

```mermaid
flowchart TD
    A[Choose Role and Interview Type] --> B[Choose Difficulty, Duration, Language]
    B --> C[Choose Voice or Text]
    C --> D[Build Interview Plan]
    D --> E[Start Session]
    E --> F[Ask Question]
    F --> G{Input Mode}
    G -->|Voice| H[STT and Transcript]
    G -->|Text| I[Typed Answer]
    H --> J[Validate Answer State]
    I --> J
    J --> K{Pause, Network Failure, or Continue?}
    K -->|Pause / Failure| L[Save Confirmed State]
    L --> M[Explicit Resume]
    M --> F
    K -->|Continue| N[Check Topic Coverage and Follow-up Limit]
    N --> O{More Questions?}
    O -->|Yes| F
    O -->|No| P[Complete Session]
    P --> Q[Evaluate with Versioned Rubric]
    Q --> R[Evidence-Based Report]
    R --> S[Separate Coaching and Improvement Plan]
```

## Interview session states

```mermaid
stateDiagram-v2
    [*] --> active
    active --> paused: User pauses
    active --> interrupted: Network/browser interruption
    paused --> active: Explicit resume
    interrupted --> active: Explicit recovery
    active --> completed: Finish normally
    active --> abandoned: Confirm early exit
    paused --> abandoned: Confirm abandon
    interrupted --> abandoned: Confirm abandon
    active --> expired: Expiry policy
    paused --> expired: Expiry policy
    interrupted --> expired: Expiry policy
    completed --> [*]
    abandoned --> [*]
    expired --> [*]
```

### Voice and text are equal session paths

The user can switch between voice and text without losing the current question or answer.

Voice requires:
- Explicit microphone permission.
- An approved STT provider or verified browser capability.
- Transcript confidence and correction.
- Safe handling of pauses and interruptions.
- No raw audio retention.

If voice fails, the session should preserve confirmed state and offer text mode. A network outage is not a wrong answer.

### Evaluation dimensions

Interview evaluation separates:
- Technical correctness.
- Reasoning.
- Completeness.
- Communication effectiveness.
- Speech delivery, where applicable.

A fluent answer must not receive a higher technical correctness score merely because it sounds polished. Poor delivery must not erase correct technical content.

The report begins with a concise summary and provides expandable evidence and question-level details. Uncertain evidence is labelled clearly.

---

# 9. Core workflow: Learning Hub and RAG

RAG means **Retrieval-Augmented Generation**. In ULTRON AI, it means retrieving relevant passages from documents selected by the user and using those passages to construct a supported answer.

```mermaid
flowchart TD
    A[Upload PDF / DOCX / TXT / PPTX / Markdown] --> B[Validate File and Ownership]
    B --> C[Extract Text and Structure]
    C --> D[Split into Chunks]
    D --> E[Create Embeddings]
    E --> F[(PostgreSQL + pgvector)]
    F --> G[User Selects Documents]
    G --> H[Question]
    H --> I[Retrieve Relevant Chunks from Selected Documents Only]
    I --> J{Enough Supporting Evidence?}
    J -->|No| K[Abstain and Explain Limitation]
    J -->|Yes| L[Generate Grounded Answer]
    L --> M[Attach Page / Passage / Section Citations]
    M --> N[Display Answer and Source Links]
```

## Why selected-document grounding matters

A general AI model may know many things, but the Learning Hub has a stricter job: answer from the documents the user selected.

This reduces unsupported blending of general knowledge into a document-based answer.

### Learning Hub capabilities

- Ask questions about selected documents.
- Generate concise or detailed summaries.
- Organize topics.
- Create quizzes.
- Track quiz history and weak topics.
- Recommend relevant document sections for interview preparation.

### Document safety

Uploaded documents are untrusted data. They cannot override system instructions, grant tools, or authorize actions. ULTRON must validate files, isolate user data, and prevent prompt injection from turning document text into executable instructions.

Deleting a document must also remove its extracted text, chunks, embeddings, caches, and document-specific generated artifacts under the deletion policy.

---

# 10. Career roadmaps and progress loop

Roadmaps turn identified gaps into practical work.

```mermaid
flowchart TD
    A[Confirmed Profile and Skills] --> D[Skill Gap Analysis]
    B[Primary and Secondary Career Goals] --> D
    C[User Time and Preferences] --> E[Roadmap Proposal]
    D --> E
    E --> F[Tasks, Resources, Prerequisites, Deliverables]
    F --> G[User Reviews Roadmap]
    G --> H{Approve?}
    H -->|Yes| I[Active Roadmap]
    H -->|Edit| J[Revise Proposal]
    H -->|No| K[Keep Current Roadmap]
    J --> G
    I --> L[Learning and Practice]
    L --> M[Evidence and Assessment]
    M --> N[Progress Update]
    N --> O[Propose Skill/Profile Update]
    O --> P{User Confirms?}
    P -->|Yes| A
    P -->|No| I
```

### Roadmap task design

Each task should include:
- A clear objective.
- Short instructions.
- A resource or learning activity.
- Estimated duration.
- Prerequisites.
- A deliverable.
- Difficulty.
- Assessment method.
- Evidence/outcome.
- Related role and skill.

The system supports multiple career goals. Shared foundational tasks can contribute to more than one role branch.

A completed course or quiz is learning activity, not automatic proof of professional competence.

---

# 11. Data architecture

PostgreSQL is the main durable data store. pgvector supports semantic retrieval for the Learning Hub.

```mermaid
flowchart TB
    subgraph Relational["PostgreSQL: Durable Application Data"]
        USERS[Users and Authentication]
        PROFILE[Profiles, Resumes, Skills, Evidence]
        CAREER[Goals, Roles, Jobs, Matches]
        INTERVIEW[Plans, Sessions, Questions, Answers, Reports]
        LEARNING[Documents, Ingestion Status, Conversations, Quizzes]
        PROGRESS[Roadmaps, Tasks, Progress]
        ADMIN[Admin, Audit, Security, Provider Registry]
    end

    subgraph Vector["pgvector"]
        EMB[Document Chunk Embeddings]
    end

    subgraph FileStore["Private File Storage"]
        ORIGINAL[Original Resumes and Learning Documents]
        EXPORTS[User Exports]
    end

    subgraph Workflow["Workflow State"]
        CHECKPOINTS[LangGraph Checkpoints]
        QUEUE[Background Job Records]
    end

    USERS --> PROFILE
    USERS --> CAREER
    USERS --> INTERVIEW
    USERS --> LEARNING
    USERS --> PROGRESS
    USERS --> ADMIN
    LEARNING --> EMB
    PROFILE --> ORIGINAL
    LEARNING --> ORIGINAL
    USERS --> EXPORTS
    INTERVIEW --> CHECKPOINTS
    LEARNING --> CHECKPOINTS
    LEARNING --> QUEUE
```

## Important data principles

- User ownership is explicit.
- Every user-facing record is authorized server-side.
- Durable business records are separate from workflow checkpoints.
- Rubrics, score formulas, role catalogues, and roadmaps are versioned.
- Profile facts retain provenance.
- Deletion propagates through files, extracted text, embeddings, caches, and derived records.
- Backups include coordinated database and file manifests.
- The database is not publicly exposed.

---

# 12. Security, privacy, and user control

Security is a product feature, not a final deployment task.

## Security model

```mermaid
flowchart TD
    REQ[Incoming Request] --> AUTH[Authenticate Session]
    AUTH --> ROLE[Check Role and Permissions]
    ROLE --> OWNER[Check Record Ownership]
    OWNER --> VALIDATE[Validate Input and State]
    VALIDATE --> POLICY[Apply Business and Privacy Rules]
    POLICY --> ACTION[Perform Allowed Action]
    ACTION --> AUDIT[Record Required Audit Event]
    AUDIT --> RESPONSE[Return Safe Response]
```

### Core protections

- Secure password hashing.
- HttpOnly/Secure/SameSite session cookies.
- CSRF protection.
- Rate limiting.
- Server-side ownership checks.
- Private file storage.
- Safe upload validation.
- Least-privilege admin permissions.
- Secret management and rotation.
- TLS and restricted network exposure.
- Dependency and container security checks.
- Redacted logs.
- Incident response and provider kill switches.

### Privacy commitments

- Raw interview audio is not stored.
- Private user content is not used for platform-wide model improvement.
- External data processing is disclosed.
- Provider retention and training terms are checked.
- Admins do not automatically see private resumes, transcripts, or learning documents.
- Users can export and delete their data.
- Deletion status must honestly distinguish primary deletion from backup expiry.

### Backup and recovery

Backups must be encrypted before upload, stored off-instance, and independent of the primary hosting account where possible.

A backup is not proven merely because a file exists. It must be restored into an isolated environment and checked.

---

# 13. Technology stack

The selected stack aims to balance capability, portability, low operating cost, and ease of development on modest hardware.

| Layer | Technology | Purpose |
|---|---|---|
| Frontend structure | HTML5 | Semantic page structure |
| Styling | CSS3 | Responsive UI, themes, design system |
| Frontend logic | Modular Vanilla JavaScript | UI state, API calls, interactions |
| PWA | Web App Manifest, Service Worker, browser APIs | Installation and selected offline support |
| Backend | Python 3.12 + FastAPI | APIs and application logic |
| Validation | Pydantic | Typed request/response and workflow contracts |
| Database | PostgreSQL | Durable relational data |
| Vector search | pgvector | Semantic document retrieval |
| ORM/data access | SQLAlchemy or verified existing repository choice | Database access |
| Migrations | Alembic | Versioned schema changes |
| Agent orchestration | LangGraph | Supervisor and specialist workflows |
| LLM integrations | LangChain where useful | Model/tool integration |
| RAG framework | LlamaIndex only if justified | Optional retrieval functionality |
| AI evaluation | DeepEval + deterministic tests | Evaluation and regression testing |
| Real-time communication | FastAPI WebSockets | Interview session events |
| Reverse proxy | Nginx or Caddy | HTTPS and request forwarding |
| Packaging | Docker Compose | Reproducible local/deployment services |
| Background work | PostgreSQL-backed queue or verified free alternative | Long-running jobs |
| Testing | Python test tooling + frontend/browser tests | Automated quality checks |
| Deployment target | OCI Always Free preferred, subject to verification | Potential production hosting |
| Backup | Configurable independent encrypted destination | Recovery and portability |

### Important technology choices

#### Why Vanilla JavaScript?

- No frontend build-step overhead.
- Small runtime footprint.
- Straightforward static serving.
- Easier local setup.
- Suitable for responsive Windows and Android experiences.

The code must still be modular and maintainable. Vanilla JavaScript is not permission to put the entire application in one file.

#### Why FastAPI?

- Python-based backend.
- API-first architecture.
- Pydantic integration.
- Async support.
- WebSocket support.
- Suitable integration path for the Python AI ecosystem.

#### Why PostgreSQL and pgvector?

PostgreSQL stores structured application data. pgvector adds vector similarity search for document retrieval without requiring a separate vector database at the start.

#### Why LangGraph?

Interview sessions, multi-step resume workflows, and document processing need state, routing, controlled steps, and recovery. LangGraph provides orchestration and checkpointing for these workflows.

#### Why a modular monolith?

It avoids the operational burden of many services while preserving clear internal module boundaries. The product can split services later if measured needs justify it.

---

# 14. External AI and provider strategy

Provider selection is deliberately evidence-based rather than hard-coded around a vendor.

```mermaid
flowchart TD
    TASK[AI / Voice / Embedding Task] --> ROUTER[Central Provider Router]
    ROUTER --> POLICY[Check Approved Provider Registry]
    POLICY --> QUOTA[Check Free Quota and Rate Limit]
    QUOTA --> PRIVACY[Check Data and Privacy Approval]
    PRIVACY --> READY{Provider Available?}
    READY -->|Yes| CALL[Call Approved Adapter]
    READY -->|No| ALT{Another Approved Free Provider?}
    ALT -->|Yes| ROUTER
    ALT -->|No| DEGRADE[Preserve State and Degrade Gracefully]
    CALL --> RESULT[Validate and Return Result]
    DEGRADE --> USER[Explain Limitation / Offer Text Fallback]
```

Every provider must be reviewed for:
- Current free quota.
- Rate limits.
- Language performance.
- Latency and reliability.
- Privacy and retention.
- Data-training terms.
- Region and account requirements.
- Commercial/public-use terms.

No paid fallback. No infinite retries. Optional BYOK may be supported, but it is not required for normal product access.

---

# 15. PWA and device experience

ULTRON AI is a web application that can be installed as a PWA where supported.

## Windows and Android experience

```mermaid
flowchart LR
    subgraph Windows["Windows Laptop"]
        W1[Chrome / Edge / Firefox]
        W2[Responsive Web App]
        W3[Keyboard and Large-Screen Layout]
        W1 --> W2 --> W3
    end

    subgraph Android["Android Phone"]
        A1[Supported Browser]
        A2[Installable PWA]
        A3[Touch-Friendly Layout]
        A4[Microphone and Audio APIs]
        A1 --> A2 --> A3
        A3 --> A4
    end
```

### Offline behavior

Offline support is intentionally limited:
- App shell can load.
- Eligible non-sensitive content may be cached.
- Safe drafts may be preserved.
- Online AI, job refresh, server-side RAG, and voice services are clearly marked unavailable when offline.

Do not cache raw audio or authentication secrets. Shared-device data must be cleaned up safely on logout.

### Browser limitations

Mobile browsers may suspend microphone capture when the app is backgrounded or the device is locked. ULTRON must preserve confirmed session state, detect interruptions where possible, and require explicit resume. It must not promise continuous background recording.

---

# 16. Admin Console

The Admin Console is a separate, role-protected operational workspace. It is not part of the five primary user navigation items.

```mermaid
flowchart TB
    ADMIN[Authorized Admin] --> OVERVIEW[Overview]
    ADMIN --> USERS[Users]
    ADMIN --> PROVIDERS[AI Providers]
    ADMIN --> SOURCES[Job Sources]
    ADMIN --> SECURITY[Security]
    ADMIN --> HEALTH[System Health]
    ADMIN --> SUPPORT[Feedback and Issues]

    PROVIDERS --> QUOTA[Quota, Latency, Errors, Kill Switch]
    SOURCES --> COMPLIANCE[Permissions, Refresh, Health]
    SECURITY --> EVENTS[Security Events and Audit]
    HEALTH --> INFRA[CPU, RAM, Disk, DB, Workers, Backups]
    USERS --> ACCOUNT[Verification, Usage, Restrictions, Deletion Status]
```

Admin capabilities include:
- User/account operations.
- Provider health and quota management.
- Job-source compliance and health.
- Security event investigation.
- Infrastructure and backup monitoring.
- Feedback and issue management.

Admin permissions are granular and least-privilege. Private user content is not visible by default. Sensitive actions require reauthentication and an audit event.

---

# 17. Deployment and ₹0 cost strategy

The operating target is ₹0 by default. This is a hard constraint, not a claim that any cloud provider guarantees permanent free capacity.

## Preferred deployment direction

OCI Always Free is the preferred production target, subject to:
- Current official documentation.
- Actual account eligibility.
- Regional capacity.
- Storage and compute availability.
- Account verification requirements.
- Current free-tier terms.

Planning assumptions previously considered include an A1 Ampere VM, Docker Compose, FastAPI, workers, PostgreSQL + pgvector, and an HTTPS reverse proxy. These must be re-verified before use.

## Deployment flow

```mermaid
flowchart TD
    DEV[Local Development on Windows] --> TEST[Automated Tests]
    TEST --> REVIEW[Code and Security Review]
    REVIEW --> PHASE[Phase Acceptance Checks]
    PHASE -->|Fail| FIX[Fix and Retest]
    FIX --> TEST
    PHASE -->|Pass| NEXT[Next Internal Phase]
    NEXT --> COMPLETE{All V1 Phases Complete?}
    COMPLETE -->|No| DEV
    COMPLETE -->|Yes| RESTORE[Independent Backup and Restore Drill]
    RESTORE --> SECURITY[Final Security and Privacy Gate]
    SECURITY --> COST[Verify ₹0 Hosting and Provider Plan]
    COST --> RELEASE[Developer Release Approval]
    RELEASE --> DEPLOY[Public Deployment]
```

### What happens if OCI is unavailable?

Do not force deployment to an unsuitable free host. Evaluate alternatives against the complete requirements: persistent PostgreSQL + pgvector, workers, WebSockets, storage, backups, security, and ₹0 operation.

If no candidate qualifies, remain local or in a private beta environment.

### No partial public launch

The product is developed in internal phases, but public launch is held until all planned V1 features are implemented, tested, polished, and accepted.

---

# 18. Development roadmap

```mermaid
flowchart LR
    P0[Phase 0<br/>Audit and Foundation] --> P1[Phase 1<br/>Text-First Product]
    P1 --> P2[Phase 2<br/>Voice Interview]
    P2 --> P3[Phase 3<br/>RAG Learning Hub]
    P3 --> P4[Phase 4<br/>Roadmaps, Progress, Admin]
    P4 --> P5[Phase 5<br/>Integration, PWA, Security, Recovery]
    P5 --> P6[Phase 6<br/>Release Candidate and Public Launch]
```

| Phase | Main deliverable | Release meaning |
|---|---|---|
| 0 | Repository audit, architecture, local foundation | Development foundation only |
| 1 | Auth, profile, career intelligence, text interviews, reports | Internal milestone |
| 2 | Voice interview and communication coaching | Internal milestone |
| 3 | Document ingestion and RAG Learning Hub | Internal milestone |
| 4 | Roadmaps, progress, admin operations | Internal milestone |
| 5 | Full integration, PWA, security, backups, restore, acceptance | Release candidate |
| 6 | Final verification and approved deployment | Public release only after sign-off |

A phase passing does not mean the product is ready for public use. The final release gate applies to the entire product.

---

# 19. What ULTRON AI will not do

To keep the product safe, honest, and affordable, V1 will not:
- Automatically apply to jobs.
- Automatically message recruiters.
- Bypass job-site access controls.
- Claim that a resume upload independently verifies a qualification.
- Silently modify confirmed profile facts.
- Penalize users for network failures.
- Score personality, accent, or psychological traits.
- Store raw interview audio.
- Answer document-grounded questions using unsupported general knowledge.
- Execute untrusted code on the application server.
- Use paid AI or hosting as an automatic fallback.
- Launch publicly while core features are unfinished.
- Claim that a backup works without a successful restore test.
- Promise continuous background microphone capture on mobile browsers.
- Promise permanent availability of free cloud resources.

---

# 20. Quality and release standards

ULTRON AI is ready only when the complete user journey works and the system has passed its quality gates.

## Required test areas

- Authentication and session security.
- Cross-user data isolation.
- Resume extraction and approval.
- Profile provenance and deletion.
- Job eligibility and deterministic match scoring.
- Source permission and freshness handling.
- Interview planning and session state transitions.
- Pause, resume, interruption, and recovery.
- Voice/text switching.
- Evaluation evidence and rubric consistency.
- RAG grounding, citations, abstention, and prompt-injection resistance.
- Document deletion and embedding cleanup.
- Admin permissions and audit.
- PWA and responsive behavior.
- Accessibility.
- Performance on Windows and Android.
- Provider outage and quota handling.
- Backup integrity and independent restore.
- Rollback and recovery.

## Final release checklist

```mermaid
flowchart TD
    A[All Features Implemented] --> B[All Critical Tests Pass]
    B --> C[Security and Privacy Review Pass]
    C --> D[Cross-User Isolation Pass]
    D --> E[Backup Restore Passes Independently]
    E --> F[Deletion and Retention Verified]
    F --> G[External Providers and Sources Re-Verified]
    G --> H[₹0 Cost Plan Verified]
    H --> I[Windows and Android Acceptance Pass]
    I --> J[Developer Approval]
    J --> K[Public Release]
```

A feature is not complete merely because its code exists. It must work end-to-end, handle failure, preserve data safely, pass tests, and be documented.

---

# 21. Glossary

| Term | Meaning in ULTRON AI |
|---|---|
| Agentic AI | AI workflows that plan and perform bounded multi-step tasks using approved tools |
| Supervisor | The workflow that routes a task to the appropriate specialist |
| Specialist agent | A focused workflow for a specific product responsibility |
| LangGraph | Framework used to orchestrate stateful AI workflows |
| RAG | Retrieval-Augmented Generation, using retrieved source material to ground an answer |
| Embedding | A numerical representation of text used for semantic similarity search |
| pgvector | PostgreSQL extension for storing and searching vector embeddings |
| STT | Speech-to-Text, converting spoken audio into text |
| TTS | Text-to-Speech, converting text into spoken audio |
| WebSocket | A persistent connection used for real-time two-way events |
| PWA | Progressive Web App, a web app with installable and selected offline capabilities |
| Provenance | Information about where a fact came from and how it was confirmed |
| Deterministic logic | Logic that produces predictable results for the same inputs and version |
| Checkpoint | Saved workflow state used to resume a process |
| Idempotency | Ensuring a repeated request does not accidentally perform the same action twice |
| Circuit breaker | A control that stops repeated calls to an unhealthy provider |
| pgvector retrieval | Searching document embeddings stored in PostgreSQL |
| RBAC | Role-Based Access Control, permissions based on assigned roles |
| RPO | Recovery Point Objective, the acceptable amount of data loss measured in time |
| RTO | Recovery Time Objective, the target time to restore service |
| BYOK | Bring Your Own Key, an optional user-provided API credential |

---

# 22. The product philosophy in one sentence

**ULTRON AI turns a person's career information, goals, learning material, and interview practice into one evidence-driven improvement loop, while keeping the user in control of their data and decisions.**

For implementation-level rules, detailed security requirements, data policies, acceptance criteria, and exact engineering constraints, use `CLAUDE.md` as the authoritative companion document.
