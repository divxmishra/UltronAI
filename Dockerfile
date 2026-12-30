# ULTRON AI application image (API + worker). Not deployed anywhere yet: public deployment
# waits for the Phase 6 release gate and explicit developer approval (CLAUDE.md §18, §23).
#
#   docker build -t ultron-app:local .
#
# - Pinned base and pinned Python dependencies; no compilers in the final image.
# - Runs as an unprivileged user; the source tree is read-only to it.
# - No secrets in the image: everything comes from the environment at run time.
FROM python:3.12.10-slim-bookworm AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --system --gid 10001 ultron \
    && useradd --system --uid 10001 --gid ultron --home-dir /app --shell /usr/sbin/nologin ultron

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-deps -r requirements.txt

COPY backend ./backend
COPY frontend ./frontend
# Bytecode is compiled once here: at run time the source is read-only and
# PYTHONDONTWRITEBYTECODE is set, so it would otherwise be recompiled on every start.
RUN python -m compileall -q backend

# Writable data lives only under /app/var (a volume in compose).
RUN mkdir -p /app/var && chown ultron:ultron /app/var
USER ultron

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --retries=3 \
    CMD ["python", "-c", "import os,sys,urllib.request as u; h=os.environ.get('ULTRON_ALLOWED_HOSTS','localhost').split(',')[0].strip(); r=u.Request('http://127.0.0.1:8000/api/v1/health/live', headers={'Host': h}); sys.exit(0 if u.urlopen(r, timeout=4).status == 200 else 1)"]

# The app port is reachable only on the private compose network (Caddy terminates TLS), so
# trusting forwarded headers from that network is safe; never publish 8000 directly.
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", \
     "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]

# Backup/restore runner (compose profile "backup"): the app image plus pg_dump/pg_restore 17
# from the PostgreSQL project's signed apt repository (Debian bookworm only ships 15, and
# pg_dump must be at least the server's major version).
FROM app AS backup
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
       https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" \
       > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-17 \
    && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*
USER ultron
HEALTHCHECK NONE
WORKDIR /app/backend
ENTRYPOINT ["python", "-m", "app.ops.backup"]
CMD ["--help"]

# Default (last) stage = the app image. Hosts that build a Dockerfile without choosing a
# target, such as Render (render.yaml, decision 0020), get the API image, not the backup one.
FROM app AS web
