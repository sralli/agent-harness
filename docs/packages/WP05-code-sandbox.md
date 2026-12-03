# WP05: Code sandbox

Wave 1 · Spec reviewer: SR2 · Migration: 0501 · Depends on: WP00, WP04

## Goal
Run agent and skill code in a locked container; forward SDK calls to the tool door.

## Owns (only edit these)
- `backend/src/harness/adapters/sandbox/`
- `backend/src/harness/sdk_runtime/`
- `docker/sandbox/`

## Build
- Docker runner: no network, read-only root, /tmp only, CPU, memory, wall-clock and SDK-call limits; one container per run, reused, removed at end.
- Static check before running: allowed imports only (harness_sdk, the skill's scripts, allow-listed stdlib); no threads, subprocess, socket, asyncio.
- Local socket bridge: SDK stub -> sdk_runtime -> ToolPort with the StepContext.
- Locked subprocess fallback behind the same SandboxPort when Docker is unavailable.
- Save every run to code_runs (code, hash, calls, result, error). `cleanup_orphans()` for boot.

## Docker tests
Cloud sessions have no Docker daemon. Write one SandboxPort contract suite run against both adapters. Mark Docker-only cases (network blocked at runtime, read-only root, orphan cleanup) `@pytest.mark.docker`. Owner decision D31 (3 Dec): the Docker run and static-check hardening are deferred to issue #34. WP05 merges on its functional acceptance tests; the static check is best-effort and is not reviewed for bypasses.

## Acceptance tests (write these first)
- [ ] Code that imports socket or opens a URL is rejected before running.
- [ ] Code cannot reach the network even if it tries at runtime.
- [ ] A run over its time or call limit stops with a partial result.
- [ ] Every SDK call made inside the sandbox appears in tool_calls with the right step id.

## Brief asks covered
R58, R43, R8 (see docs/asks.yaml)

## Not in this package
- Generating the SDK (WP06).
