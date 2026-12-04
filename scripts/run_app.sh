#!/usr/bin/env bash
# `make app`: Postgres, migrations, the API and the Next.js app, stopped together on Ctrl-C.
# Ports: APP_API_PORT (8000) and APP_WEB_PORT (3000). Model: HARNESS_MODEL_MODE (fake by default;
# live needs ANTHROPIC_API_KEY exported in your shell). The database harness_app is kept between runs.
set -eu
root="$(cd "$(dirname "$0")/.." && pwd)"
api_port="${APP_API_PORT:-8000}"
web_port="${APP_WEB_PORT:-3000}"
admin="$("$root/scripts/ensure_postgres.sh" | tail -n 1)"

if ! psql "$admin" -qtAc "SELECT 1 FROM pg_database WHERE datname='harness_app'" | grep -q 1; then
  psql "$admin" -qc "CREATE DATABASE harness_app" >&2
fi
export HARNESS_DATABASE_URL="${HARNESS_DATABASE_URL:-${admin%/*}/harness_app}"
if [ -z "${HARNESS_JWT_SECRET:-}" ]; then
  HARNESS_JWT_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  export HARNESS_JWT_SECRET
fi
export HARNESS_MODEL_MODE="${HARNESS_MODEL_MODE:-fake}"
export HARNESS_API_URL="http://127.0.0.1:$api_port"  # the Next.js rewrites are fixed at build time
export PYTHONPATH="$root/backend/src:$root/backend"

cd "$root/backend"
uv run python -m harness.api.demo migrate >/dev/null
cd "$root/frontend"
[ -d node_modules ] || npm ci --no-audit --no-fund
npm run build >/dev/null

set -m  # each server gets its own process group, so stopping it also stops uv, npm and node under it
pids=()
stop() { for p in "${pids[@]:-}"; do kill -TERM -- "-$p" 2>/dev/null || true; done; wait 2>/dev/null || true; }
trap 'stop; exit 0' INT TERM
trap stop EXIT

(cd "$root/backend" && exec uv run uvicorn --factory harness.api.app:create_app_from_env \
  --host 127.0.0.1 --port "$api_port" --log-level warning) &
pids+=($!)
(cd "$root/frontend" && exec npx next start -p "$web_port") &
pids+=($!)

echo "Chat app: http://localhost:$web_port  (API on :$api_port, model: $HARNESS_MODEL_MODE)"
echo "Create an account at /sign-up (any email and password), then sign in. Ctrl-C stops both."
wait
