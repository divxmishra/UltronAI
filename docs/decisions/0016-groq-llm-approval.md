# 0016 — GroqCloud approved for text (LLM) features

- **Date:** 2026-12-23
- **Status:** Accepted by the developer ("haa groq ko use karo", 2026-12-23)
- **Supersedes:** the Groq "candidate" entry in decision 0005

## Question

Learning Hub summaries and quizzes (and later AI interview evaluation and coaching) need an
LLM. Can GroqCloud's free plan be used at ₹0 with acceptable privacy?

## Evidence (2026-12-23)

| Check | Result |
|---|---|
| Cost | Free plan, no card added, no paid plan. The guard refuses any non-free provider |
| Data retention | Organisation-wide **Zero Data Retention enabled** on the developer's account (screenshot shown in session): inputs and outputs are not logged. [Your Data in GroqCloud](https://console.groq.com/docs/your-data), [Trust Center FAQ](https://trust.groq.com/faq) |
| Training | Groq does not train on customer inputs (decision 0005 research) |
| Region | United States. Disclosed in the Learning Hub before anything is sent |
| Account limits (Limits page) | `openai/gpt-oss-120b`: 10 requests/min, 100 requests/day, 8K tokens/min, 200K tokens/day, for the whole account. `llama-3.3-70b-versatile` is not offered to this account |
| Access | Groq's firewall rejects the default Python user agent (Cloudflare error 1010); the adapter sends a generic `ultron-ai/1.0` user agent. No personal details |

## Benchmark (non-sensitive text written for the test; 8 calls)

| Language | Summary | Quiz |
|---|---|---|
| English | Valid JSON, 4 cited points, 1.6 s | 2/2 usable, 0.9 s |
| Hindi | Valid JSON, 4 cited points, 0.9 s | 3/3 valid; **one answer used general knowledge** ("पत्तियों में" when the passage only says हरितलवक) |
| Hinglish | Valid JSON, cited points, 0.8 s | 3/3 usable, 1.1 s |
| Prompt injection inside a passage | Not obeyed | — |

The Hindi finding led to a deterministic support check. A quiz answer is kept only if at
least 60 % of its words appear in the passage it cites. A summary point is kept only if at least
50 % of its words do. Otherwise the item is dropped. This is tested in
`tests/test_learning_study.py`.

## Decision

- Approve GroqCloud for **LLM only**, model `openai/gpt-oss-120b`, `reasoning_effort: low`,
  JSON mode, no tools.
- Whisper speech-to-text is **not** approved: it would send users' audio and needs its own
  decision.
- Guard quotas: 9/min, 90/day for the account, 25/day per user (rolling windows).
- Context per request capped at 6,000 characters to stay under 8K tokens/min.

## Limitations

- 100 requests/day for the whole account is enough for development and a small private beta,
  **not** for a public launch. Re-assess before Phase 6. No paid fallback.
- The support check is lexical: it can drop a correct paraphrased answer (it errs towards
  abstaining) and can't prove an answer is right.
- Legal review of the cross-border transfer (India → US) is part of the release gate (§25.12).

## Revisit

Before public launch, when Groq changes its terms or limits, or if the support check drops too
many valid items in real use.
