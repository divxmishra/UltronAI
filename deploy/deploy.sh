#!/usr/bin/env bash
# Build, back up, migrate and start ULTRON AI on the server. Run from the repository root.
#   deploy/deploy.sh            deploy the current checkout
#   deploy/deploy.sh rollback   start the previous good image again (no migration)
# Migrations are additive (forward-only); rollback never touches the database, so newer
# user data is not overwritten.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f .env.prod ]] || { echo "missing .env.prod (run deploy/init-env.sh)" >&2; exit 1; }
# Values are read with --env-file / grep, never `source`d (some contain spaces and <>).
compose=(docker compose --env-file .env.prod -f compose.prod.yml)
ULTRON_DOMAIN=$(grep -E '^ULTRON_DOMAIN=' .env.prod | cut -d= -f2-)
[[ -n "$ULTRON_DOMAIN" ]] || { echo "ULTRON_DOMAIN is empty in .env.prod" >&2; exit 1; }
state=deploy/.state
mkdir -p "$state"

check() {
  for _ in $(seq 1 30); do
    if curl -fsS --max-time 5 "https://${ULTRON_DOMAIN}/api/v1/health/ready" >/dev/null; then
      echo "healthy: https://${ULTRON_DOMAIN}/"; return 0
    fi
    sleep 5
  done
  echo "NOT healthy after 150 s" >&2; return 1
}

if [[ "${1:-}" == "rollback" ]]; then
  prev=$(cat "$state/previous" 2>/dev/null) || { echo "no previous image recorded" >&2; exit 1; }
  echo "rolling back to ${prev}"
  ULTRON_IMAGE_TAG="$prev" "${compose[@]}" up -d --no-build api worker
  check
  echo "$prev" > "$state/current"
  exit 0
fi

[[ -z "$(git status --porcelain --untracked-files=no)" ]] || { echo "uncommitted changes; refusing" >&2; exit 1; }
tag=$(git rev-parse --short=12 HEAD)
export ULTRON_IMAGE_TAG="$tag"
echo "building ${tag}"
docker build --target app -t "ultron-app:${tag}" .
docker build --target backup -t "ultron-backup:${tag}" .

if "${compose[@]}" ps --status running --services 2>/dev/null | grep -qx db; then
  echo "pre-deployment backup"
  "${compose[@]}" --profile backup run --rm backup create
fi

"${compose[@]}" up -d db
"${compose[@]}" --profile migrate run --rm migrate
"${compose[@]}" up -d --no-build api worker caddy
if check; then
  [[ -f "$state/current" ]] && cp "$state/current" "$state/previous"
  echo "$tag" > "$state/current"
else
  echo "deployment unhealthy; run: deploy/deploy.sh rollback" >&2
  exit 1
fi
