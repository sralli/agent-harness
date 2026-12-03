#!/usr/bin/env bash
# Makes a Postgres reachable and prints its admin URL on stdout. Messages go to stderr.
# Order: HARNESS_DB_ADMIN_URL set > Postgres already answering on localhost:5432 >
#        docker compose Postgres (macOS or any machine with a Docker daemon) >
#        local Postgres cluster (Debian/Ubuntu cloud sessions, needs root) > clear error.
# The dev credentials below are throwaway.
set -eu
URL="${HARNESS_DB_ADMIN_URL:-postgresql://harness:harness@localhost:5432/postgres}"
here="$(cd "$(dirname "$0")/.." && pwd)"

if [ -n "${HARNESS_DB_ADMIN_URL:-}" ]; then echo "$URL"; exit 0; fi

# Debian-only: create the dev role through the postgres OS user. Needs root.
ensure_local_role() {
  su postgres -c "psql -qtc \"SELECT 1 FROM pg_roles WHERE rolname='harness'\"" | grep -q 1 || \
    su postgres -c "psql -qc \"CREATE ROLE harness LOGIN SUPERUSER PASSWORD 'harness'\"" >&2
}
can_use_local_cluster() {
  [ "$(uname -s)" = "Linux" ] && [ "$(id -u)" = "0" ] && command -v pg_ctlcluster >/dev/null 2>&1
}

if command -v pg_isready >/dev/null 2>&1 && pg_isready -q -h localhost -p 5432; then
  if ! psql "$URL" -qc "SELECT 1" >/dev/null 2>&1; then
    if can_use_local_cluster; then ensure_local_role
    else
      echo "Postgres answers on :5432 but login harness/harness failed." >&2
      echo "Set HARNESS_DB_ADMIN_URL to a superuser URL, or stop it and use docker compose." >&2
      exit 1
    fi
  fi
  echo "$URL"; exit 0
fi

if "$here/scripts/check_docker.sh" >&2; then
  docker compose -f "$here/docker-compose.yml" up -d --wait postgres >&2
  echo "$URL"; exit 0
fi

if can_use_local_cluster; then
  ver="$(ls /usr/lib/postgresql | sort -n | tail -1)"
  pg_ctlcluster "$ver" main start >&2
  for _ in $(seq 20); do pg_isready -q -h localhost && break; sleep 0.5; done
  ensure_local_role
  echo "$URL"; exit 0
fi

cat >&2 <<MSG
No Postgres available. Do one of:
  - start Docker Desktop (macOS) and re-run: this script then runs 'docker compose up postgres'
  - or set HARNESS_DB_ADMIN_URL to a Postgres superuser URL you control
MSG
exit 1
