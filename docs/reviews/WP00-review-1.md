# WP00 spine: review 1 (Opus, 3 Dec)

Verdict: request changes. Tooling is clean (ruff, pyright strict, import-linter, secret scan, coverage lists 59 xfail) and the thin path test is good, but the shared contract is too thin for 12 parallel builders, and `make check` cannot pass on macOS.

## Required fixes (all must be done before wave 1)

1. **macOS sandbox.** `adapters/subprocess_sandbox.py:59` `setrlimit(RLIMIT_AS)` fails on Darwin, so every sandbox run raises. Guard or skip that limit on darwin (keep CPU and wall-clock limits).
2. **`make check` on macOS.** `scripts/check_docker.sh:13` uses `timeout` (absent on macOS). `ensure_postgres.sh` falls to Debian-only paths needing root. Support: Docker compose Postgres when a daemon exists; local Postgres on Linux cloud sessions; a clear message otherwise.
3. **Model reuse key.** `ports/model.py:20` says attempt-independent; architecture section 8 says step and attempt; `thin_path.py:76` bumps attempt on crash rerun. Decision: `attempt` counts deliberate retries only; a crash rerun keeps the same attempt, so the key (run, step, attempt, purpose, inputs_hash) matches. `ModelCallRecord` and `model_calls` gain run_id, attempt, inputs_hash, created_at. Update architecture section 8 wording if needed (orchestrator decision; the owner may veto).
4. **StepContext** (`context.py:8`) gains thread_id, phase, code_hash, call_position (or a CallSite type), parent_step_id, subtask_id, and a tool view or read_only flag so the door can enforce read-only sub-agents and per-agent SDK views.
5. **ToolResult** (`results.py:19`): replace `ok: bool` with a `ToolOutcome` enum (ok, denied, failed, timeout, unknown, budget_exhausted, approval_required) plus call_key. `ToolCallRecord` gains run_id, position, code_hash and the outcome enum.
6. **SandboxPort** (`runtime.py:21`): `CodeRunResult` gets a status enum (ok, failed, limit_exceeded, rejected) and keeps the calls made so far, so limits end as partial results. Add allowed_tools or skill scripts dir (per-agent view), `close_run(run_id)` and `cleanup_orphans()`.
7. **Missing ports and tables:** RunStore with a `runs` table (run to thread, status incl. paused and crashed); ModelCallStore; ToolCallLog; CodeRunStore; CollectionVersionStore; SubtaskStore with a `subtasks` table (id = hash, saved by id); EventSink (artifact.saved, artifact.stale, code.*, subagent.*, recovery.*); DeliveryPort for the mock firm (send with key, query by key); AgentRegistry.
8. **Loop contract types in domain:** TurnAction union (run_skill, run_code, spawn_checks, ask_user, finish_phase); GateResult (passed, partial, blocked + reason); AgentManifest (phases, tools, skills, limits); SubagentBrief (objective, inputs, boundaries, acceptance, budget, result_schema); per-purpose output schemas for the model switch. Gates live in `agents/<name>/phases.py`, which may import only harness_sdk, so gate input and result types must be importable from harness_sdk (re-export or define there).
9. **Step history.** `StepStore.upsert` overwrites by step_id (`postgres.py:53`). Keep history: append-only `step_events` table (or key (step_id, attempt)), plus started_at and finished_at from Clock, seq, thread_id and a code_hash link.
10. **Approvals and sends.** ApprovalRecord (`records.py:117`) gains run_id, thread_id, step_id, agent, tool, recipient, packet_id, packet_version, input_versions, decided_by, decided_at, edited_args. ApprovalStore gains decide, list_pending, cancel_for_packet. `SendLedger.mark` takes a SendStatus enum (intent, sent, unknown). SendRecord gains packet_ref and timestamps.
11. **Versions and staleness.** CollectionVersionRecord (`records.py:88`) holds member ids and member hashes. Add a typed `VersionRef` for inputs and input_versions. Artifacts gain stale_reason. `form_fields` key includes the packet version (migration line 141) so v1 survives. CounselPacketRecord.readiness becomes an enum.
12. **users table** (migration lines 4 to 8) collides with FastAPI Users. Remove it from 0000; WP01 owns users. Other tables keep `user_id uuid` without a foreign key to a table that does not exist yet, or WP01 adds the key.
13. **harness_sdk may import pydantic** (architecture section 2 allows it). Fix `.importlinter` `sdk-is-standalone`.
14. **Pin shared dependencies now** in pyproject: langgraph, langgraph-checkpoint-postgres, ag-ui-langgraph, fastapi, fastapi-users[sqlalchemy], langchain-anthropic, asyncpg/psycopg as needed. Exact versions, lockfile updated.
15. **Skill record** (`results.py:57`): add version and a scripts folder (list of scripts), per the Agent Skills format.

## Owner decisions on the PR's questions
* **R11 stays xfail** until fully covered (conversations, checkpoints, artifacts, approvals). Add `tests/workflow/test_thin_path.py::test_killed_mid_run_then_restarted_finishes_with_one_artifact` to R11's tests in docs/asks.yaml with `partial: true`. AGENTS.md now says this.
* **CheckpointStore and run_checkpoints** stay as thin-path scaffolding. Mark the port docstring "thin path only, removed in WP12". WP12 replaces them with LangGraph's saver and drops the table. WP21 must not build on them.
* **No Docker daemon in cloud sessions.** Keep the subprocess fallback. WP05 will mark Docker-only tests `@pytest.mark.docker`, auto-skipped when no daemon; add that marker and the auto-skip to conftest now.

## Nice to have (do if quick)
* Typed error instead of RuntimeError at `thin_path.py:126`; no "research" default agent at `thin_path.py:77`.
* A test that every adapter implements its whole Protocol.
* `user_id` indexes on every per-user table.
* `ModelInputs.instructions` default "" is a stand-in; make it required or Maybe.
* SourceRecord: split fetch_status from fetched_at; ExcerptRecord: locator, units; FindingRecord: conflicts_with.
* Errors: ManifestInvalid, ApprovalMismatch, InterruptPending.
* Static test that skills/ and agents/ import only harness_sdk and the standard library.
* Move the db-marked migration test out of tests/unit, or add `make test-fast` running `-m "not db"`.
