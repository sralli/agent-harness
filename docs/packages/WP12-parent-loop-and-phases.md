# WP12: Parent loop and phases

Wave 2 · Spec reviewer: SR5 · Migration: 1201 · Depends on: WP03, WP04, WP05, WP09, WP10

## Goal
Run agents through phases; one action per turn; gates in code; a StepRecord every turn.

## Owns (only edit these)
- `backend/src/harness/core/loop/`

## Build
- Root graph: router node plus one subgraph per loaded agent (added from the registry).
- Turn actions from architecture section 5; ask_user via interrupt; durability sync.
- Gates are pure functions declared by each agent; a failing gate yields partial or blocked with a reason.
- Replace the spine's CheckpointStore and run_checkpoints with LangGraph's AsyncPostgresSaver; this package's migration drops run_checkpoints.
- Budget wiring from agent limits (60 tool calls, 30 model turns, 30 s per step, 2 retries).

## Acceptance tests (write these first)
- [ ] Every turn writes a StepRecord with status, blocker, input versions, outputs and next action.
- [ ] 'Mark it ready' from the user never passes a failing gate.
- [ ] Limits end the run as partial with outputs saved.

## Brief asks covered
R35, R36, R38, R8, R51 (see docs/asks.yaml)

## Not in this package
- Sub-agents (WP15).
