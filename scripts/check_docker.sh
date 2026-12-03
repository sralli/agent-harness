#!/usr/bin/env bash
# Reports whether Docker works in this session. Exit 0: Docker sandbox usable.
# Exit 1: use local Postgres and the locked subprocess sandbox (architecture section 6).
set -u
if ! command -v docker >/dev/null 2>&1; then
  echo "docker: CLI not installed -> fallback: local Postgres + subprocess sandbox"; exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "docker: CLI present but no daemon reachable -> fallback: local Postgres + subprocess sandbox"
  exit 1
fi
if ! timeout 120 docker run --rm hello-world >/dev/null 2>&1; then
  echo "docker: daemon up but 'docker run hello-world' failed -> fallback"; exit 1
fi
echo "docker: working -> use docker compose postgres and the Docker sandbox"
