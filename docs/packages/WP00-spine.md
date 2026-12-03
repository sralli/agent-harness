# WP00: Spine

Wave 0 · Spec reviewer: Owner + code reviewer · Migration: 0000 · Depends on: nothing

## Goal
Lay down the skeleton every other package plugs into, plus one thin path that already works end to end.

## Owns (only edit these)
- everything not owned by another package (repo skeleton)
- `backend/src/harness/domain/`
- `backend/src/harness/ports/`
- Makefile
- `pyproject.toml`
- `docker-compose.yml`
- `backend/tests/asks/ (placeholders)`

## Build
- uv project (Python 3.12), ruff, pyright strict, import-linter contracts from architecture section 2, pytest, pre-commit, gitleaks-style secret scan.
- `make setup | check | test | coverage | demo` targets; `make check` must finish in under 2 minutes.
- domain: StepContext, StepStatus, Known/Unknown/Unverified, typed errors, the tool catalog format (`ToolSpec`: name, input model, output model, kind, safe_to_repeat), record models for every table in architecture section 4.
- ports: every Protocol in architecture section 3 with final signatures and docstrings.
- Baseline migration 0000 with all tables (other packages may add columns in their own migrations).
- docker-compose: postgres 16; a sandbox image build stub.
- A thin end-to-end path with in-memory fakes behind the ports: message -> trivial router -> a one-phase demo agent -> one skill run as code through a subprocess sandbox stub -> one SDK call through a stub gateway -> one artifact saved -> one StepRecord -> process restart resumes from the Postgres checkpoint.
- `scripts/check_docker.sh` that reports whether Docker works in this session (used to decide the sandbox fallback).
- One placeholder test per brief ask in `backend/tests/asks/test_rNN_<slug>.py`, marked xfail with the ask text, generated from docs/asks.yaml.
- `scripts/coverage_report.py` reading docs/asks.yaml plus pytest results into a table.
- Frontend: empty Next.js app in `frontend/` with lint and typecheck wired into `make check`.

## Acceptance tests (write these first)
- [ ] `make check` passes on a clean clone with only Docker, uv and Node installed.
- [ ] import-linter fails if core imports an adapter (prove with a deliberately bad test fixture module that is excluded after).
- [ ] The thin path test sends a message, kills the process mid-run, restarts, and the run completes with exactly one artifact and a full set of StepRecords.
- [ ] `make coverage` prints all 59 asks, all xfail.

## Brief asks covered
R11, R34, R50 (see docs/asks.yaml)

## Not in this package
- Real auth, real sandbox, real agents: later packages.
