#!/usr/bin/env bash
# Makes a Postgres reachable and prints its admin URL on stdout.
# Order: HARNESS_DB_ADMIN_URL already set > Postgres already listening > docker compose >
# local Postgres 16 cluster (Debian pg_ctlcluster). The dev credentials below are throwaway.
set -eu
URL="${HARNESS_DB_ADMIN_URL:-postgresql://harness:harness@localhost:5432/postgres}"
ensure_local_role() {
  su postgres -c "psql -qtc \"SELECT 1 FROM pg_roles WHERE rolname='harness'\"" | grep -q 1 || \
    su postgres -c "psql -qc \"CREATE ROLE harness LOGIN SUPERUSER PASSWORD 'harness'\"" >&2
}
if [ -n "${HARNESS_DB_ADMIN_URL:-}" ]; then echo "$URL"; exit 0; fi
if pg_isready -q -h localhost -p 5432; then
  psql "$URL" -qc "SELECT 1" >/dev/null 2>&1 || ensure_local_role
  echo "$URL"; exit 0
fi
here="$(cd "$(dirname "$0")/.." && pwd)"
if "$here/scripts/check_docker.sh" >&2; then
  docker compose -f "$here/docker-compose.yml" up -d --wait postgres >&2
else
  ver="$(ls /usr/lib/postgresql | sort -n | tail -1)"
  pg_ctlcluster "$ver" main start >&2
  for _ in $(seq 20); do pg_isready -q -h localhost && break; sleep 0.5; done
  ensure_local_role
fi
echo "$URL"
