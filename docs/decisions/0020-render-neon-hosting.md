# 0020 — Hosting on Render (free web service) + Neon (free PostgreSQL)

- **Status:** Accepted by the developer 2026-12-29 ("render aur neon wala karo approval hai").
  Email through Brevo is **not** approved yet (see below).
- **Spec:** CLAUDE.md §2 (database and hosting), §13, §16, §18, §25 items 1–3, 8
- **Supersedes for now:** the OCI VM target (decision 0013 / `compose.prod.yml`). That layout
  stays in the repository for later; nothing in it was removed.

## Why

OCI Always Free needs a credit card, or a debit card that works like one. The developer has
neither. Every no-card option researched on 2026-12-28 had compromises. Render plus Neon was
the only one that keeps a public HTTPS URL, a persistent PostgreSQL with pgvector, and ₹0
without trial credits.

## What is used

| Piece | Free plan facts (checked 2026-12-29) | Source |
|---|---|---|
| Render web service | 512 MB RAM, 0.1 CPU. Sleeps after 15 min without requests and takes about a minute to wake. 750 instance hours a month. Local disk is wiped on every restart or deploy. No pre-deploy command. Outbound SMTP 465/587 blocked (25 blocked on every plan). | https://render.com/docs/free , https://render.com/docs/outbound-connections , https://render.com/changelog/free-web-services-will-no-longer-allow-outbound-traffic-to-smtp-ports |
| Neon PostgreSQL | 1 GB storage per project, 100 CU-hours per project per month. Compute suspends after 5 min idle and cannot be disabled. pgvector available. No card. | https://neon.com/docs/introduction/plans , https://neon.com/faqs/free-plan-limits-and-quotas |

Region: Render **Singapore**. Create the Neon project in **AWS Asia Pacific (Singapore)** too,
so the app and the database sit close together. The Neon region list was not confirmed from
documentation; choose it in the Neon console.

## Code changes this needed

- **Files in the database** (`ULTRON_STORAGE_BACKEND=database`, `stored_files` table,
  migration 0017). The disk is not persistent, so resumes, documents and exports are stored
  as rows. The same key format, ownership checks and deletion paths apply.
  - A total cap (`ULTRON_STORAGE_DB_MAX_BYTES`, default 600 MB) returns a clear "storage
    full" error (507) instead of filling the 1 GB database.
  - Learning documents are capped at 10 MB on Render.
- **Worker inside the web process** (`ULTRON_EMBEDDED_WORKER=true`). Free Render has no
  background workers.
  - The job loop runs on a thread. Queuing a job wakes it at once. When idle it waits up to
    10 minutes instead of polling every few seconds, so Neon can suspend and save
    compute hours.
  - While Render sleeps, nothing runs. Queued jobs and the daily retention run happen on the
    next request.
- **Start command** `python -m app.ops.serve`:
  - fills the host name from `RENDER_EXTERNAL_HOSTNAME`;
  - runs migrations (there is no pre-deploy command on free);
  - serves on `$PORT` behind Render's proxy.
- **Health check** `/api/v1/health/live` is exempt from the trusted-host check, because the
  platform probe may not send the public host name. It returns only `{"status": "ok"}`.
- **Neon URLs** (`postgres://` or `postgresql://`) are rewritten to the psycopg driver.
- **Email over HTTPS** (Brevo adapter). The Gmail SMTP route from decision 0019 cannot work
  on Render free.
- The Dockerfile's last stage is now the app image (`web`), because Render builds the last
  stage.

## Email: Brevo needs a separate approval

Brevo would receive each recipient's email address and the message: a one-time link or a
short notice.

- **Free plan:** 300 emails a day, no card. These figures come from Brevo's own pages:
  https://www.brevo.com/features/email-api/
- **Hosting:** in the EU (OVH France/Germany, Google Cloud Belgium):
  https://help.brevo.com/hc/en-us/articles/360001005510-Data-storage-location
- **DPA:** limits processing to the customer's instructions:
  https://www.brevo.com/legal/termsofuse/ . It says nothing explicit about model training.
- **Gmail senders:** a gmail.com sender cannot be authenticated, and Brevo replaces it with a
  Brevo address. This was reported in Brevo's help centre; the page could not be fetched
  directly.

Until the developer approves, the registry keeps Brevo as a **candidate** and every send is
refused. The delivery ledger then records `provider_unavailable`. Email/password sign-ups
cannot verify their address, so sensitive actions stay locked for them. Google sign-in works
without email.

## Measured locally (rehearsal 2026-12-30/31)

Docker, `--memory 512m --cpus 0.1`, empty database, same environment as `render.yaml`. The
results are in docs/OPERATIONS.md, "Render + Neon".
- Memory peaked at about 90 MB of the 512 MB limit.
- Sign-in, a resume upload into the database and extraction by the embedded worker all
  worked.
- Start-up took minutes, but that laptop was overloaded: `import fastapi` alone took 33 s
  without any CPU limit. Real Render cold-start time will be measured after the first deploy.

## Risks and limits (honest)

- **Not high availability.** One small instance. Render may restart it at any time. Cold
  starts take about a minute.
- **Slow on 0.1 CPU.** The first deploy runs every migration.
- **Neon storage.** Everything, including files, shares 1 GB.
- **Neon compute.** 100 CU-hours a month runs out if the app is busy around the clock. Set
  the compute size to the minimum (0.25 CU) in the Neon console.
- **Backups.**
  - The server cannot keep backup files or the external deletion-ledger copy, because its
    disk is ephemeral.
  - Encrypted backups are made from the developer's laptop with `python -m app.ops.backup
    create`, pointed at Neon (docs/BACKUP_RESTORE.md). Each backup also writes the
    deletion-ledger file on the laptop.
  - Deletions made after the newest laptop backup are lost only if Neon itself is lost.
  - The data-loss window equals the time since the last laptop backup.
- **Processors.** Render (hosting, Singapore) and Neon (database, Singapore) now hold all user
  data. Both are disclosed on the privacy page.

## Revisit

- If a card-free VM becomes available (OCI or similar): move back to `compose.prod.yml`.
- Before inviting many users: check Neon storage, CU-hours and Brevo's daily cap.
- Re-check Render and Neon free terms every three months.
