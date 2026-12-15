# 0005 — LLM and embedding providers: Phase 0 research

- **Date:** 2026-12-15
- **Status:** Research recorded. **No provider is approved yet.** The registry
  (`backend/app/providers/catalog.py`) mirrors this file.

## Product need
- LLM: structured extraction (resume), interview planning, follow-ups, evaluation, grounded RAG
  answers. It must handle English, Hindi and Hinglish.
- Embeddings: Learning Hub retrieval (pgvector), multilingual.
- Constraints: ₹0 with no payment method, no training on user data, disclosed retention and region,
  and a kill switch.

## Findings

| Provider | Cost | Trains on inputs? | Retention / region | Verdict |
|---|---|---|---|---|
| **GroqCloud** | Free plan (limits per organisation) | **No**: Services Agreement §4.2 prohibits training "unless explicitly granted permission" | Not retained by default. Up to 30 days only for abuse/reliability investigation. ZDR available to all customers. Data in US (GCP). | **Candidate** |
| **multilingual-e5-small (local, ONNX/CPU)** | ₹0 (runs on our host) | No (local) | Never leaves our infrastructure | **Candidate** (embeddings) |
| Google Gemini API, unpaid quota | Free | **Yes**: unpaid-service content is used to improve Google products, and humans may review it | Global | **Rejected** for user data |
| Cerebras Inference | **Trial credits only**. Official docs say there is no renewing no-cost tier. | Not established | Not established | **Rejected** |
| Mistral free mode | Conflicting reports | Conflicting reports | EU (reported) | **Unverified** |

### Evidence: GroqCloud (official pages, read 2026-12-15)
- https://console.groq.com/docs/your-data: "By default, Groq does not retain customer data for
  inference requests." Also "All customers may enable Zero Data Retention (ZDR)", and "retained in
  Google Cloud Platform (GCP) buckets located in the United States."
- https://console.groq.com/docs/legal/services-agreement (last modified 2026-06-22), §4.2: "Groq
  is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or
  other models, unless explicitly granted permission or instructed by Customer."
- §3.6: the DPA does **not** apply to Beta Services. Therefore preview models are excluded.
- §6.3(d)(iii) prohibits use "in a manner intended to avoid incurring Fees". We must not split
  load across multiple accounts or keys to stretch free limits.
- https://console.groq.com/docs/rate-limits: "Rate limits apply at the organization level". The
  published table is ambiguous between Free and Developer plans, so actual free limits must be
  read from the account's Limits page.
- https://console.groq.com/docs/models lists these production models: `llama-3.3-70b-versatile`,
  `llama-3.1-8b-instant`, `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `whisper-large-v3`,
  `whisper-large-v3-turbo`.
- Not yet confirmed: whether the free plan requires a payment method, and the Acceptable Use
  policy (https://console.groq.com/docs/legal/ai-policy).

### Evidence: others
- Gemini: https://ai.google.dev/gemini-api/terms (unpaid services section) and
  https://ai.google.dev/gemini-api/docs/logs-policy
- Cerebras: https://inference-docs.cerebras.ai/support/rate-limits
- Mistral: only secondary sources with conflicting claims were found. Re-check official docs if
  this becomes relevant.
- multilingual-e5-small: model card https://huggingface.co/intfloat/multilingual-e5-small and
  fastembed support https://github.com/qdrant/fastembed. No Hindi-specific benchmark of the
  base model was found, so we must benchmark it ourselves.

## Remaining steps before APPROVED (Phase 1 for the LLM, Phase 3 for embeddings)
1. The developer creates a GroqCloud account and records:
   - whether a payment method was required (if yes, Groq is rejected),
   - the free-plan Limits page values,
   - ZDR enabled in Data Controls.
2. Read the Acceptable Use policy.
3. Benchmark on a small **non-sensitive** fixture set (no real resumes or transcripts):
   English, Hindi (Devanagari), Hinglish (romanised). Check structured-output validity, latency
   and refusal behaviour.
4. Write the user-facing disclosure: processing in the US by Groq. This needs legal/privacy
   review for Indian DPDP cross-border rules, per CLAUDE.md §25 item 12.
5. Embeddings: benchmark e5-small retrieval on Hindi/Hinglish fixtures. Measure RAM (about
   500 MB expected) against the 8 GB laptop and the target VM.
6. Re-check terms and limits before release (Phase 6).

## How the developer creates the key (never share it in chat)
1. Sign up at https://console.groq.com. Do **not** add a payment method. Stop and report back if
   one is demanded.
2. Settings → Data Controls → enable Zero Data Retention.
3. API Keys → create a key named `ultron-local`.
4. Paste it into the local `.env` as `ULTRON_GROQ_API_KEY=...`. `.env` is git-ignored and
   never committed.
5. Note the numbers on Settings → Limits so they can be recorded here.

## Fallback when no provider is usable
The registry raises `ProviderUnavailableError`. Features preserve state, explain the limitation,
and offer a manual or text path. There is never a paid fallback and never unbounded retries
(CLAUDE.md §11).
