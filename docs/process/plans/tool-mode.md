# Plan: a tool-mode toggle (code mode vs regular tool calls)

Owner ask (3 Dec): keep code mode as the default, add a switch to run the same agents with regular tool calls, and compare performance and quality. Build only after WP12 to WP25 are merged and the end-to-end run is green.

## What changes

| Piece | Code mode (today) | Tool mode (new) |
|---|---|---|
| Who decides each call | The model picks a skill; the skill's script calls the SDK many times in one sandbox run | The model emits one tool call per turn (Claude tool use); the loop runs it and feeds the result back |
| Where calls go | Sandbox → SDK stub → tool door | Loop → tool door directly (no sandbox) |
| Tool list | Generated SDK from `harness/domain/tools.py` | The same catalog rendered as Claude tool definitions (name, JSON schema from the input model) |
| Safety | Tool door + sandbox | Tool door only (no model-written code runs) |
| Recovery | Code run saved; reuse by code hash and call position | Each tool call keyed by run, step, turn and canonical args; same reuse in the door |

The tool door, approvals, send-once, versions, staleness and the tracker do not change. That is the point of the comparison: only the execution path differs.

## Design

1. `ExecutionMode` enum (`code`, `tools`) in `harness/domain/types.py`; chosen per run from config (`HARNESS_EXECUTION_MODE`, default `code`) and recorded on the run record and every StepRecord.
2. New port use, no new port: a `ToolTurnRunner` in `core/loop/` that, for one step, asks `ModelPort.decide(Purpose.TOOL_CALL, ...)` for the next tool call or `finish`, sends it through `ToolPort.call`, appends the typed result, and repeats up to the step's call budget.
3. Model side: `ClaudeModel` maps the catalog to Anthropic tool definitions; `FakeModel` gets tool-mode rules that replay each skill's call sequence as single calls, so tool mode runs offline too; replay mode records tool turns the same way it records decisions today.
4. Skills stay the unit of work. In tool mode a skill's SKILL.md becomes the step instructions and its scripts are not run; the model makes the same calls one by one.
5. Wiring: `api/wiring.py` builds the runner for the chosen mode. A UI toggle in the chat header sets the mode for new runs only.

## Comparison (what we report)

Same fixtures, same prompts, both modes, fake and live:

- Quality: the WP24 golden checks (competitor table, claim chart, packet fields), evidence coverage (claims with excerpts), Unknown/Unverified counts, approval and send-once tests.
- Cost and speed: model calls per run, input and output tokens, wall-clock time per phase, tool calls per step.
- Robustness: poisoned-page test, restart mid-step, changed-file rerun.

Output: `docs/evals/mode-comparison.md` with a table per metric and the raw run ids, plus the tracker showing which mode each run used.

## Packages

- WPa Tool-mode runner and mode switch (core/loop, wiring, run records). Tests: same acceptance tests as WP12 pass in both modes.
- WPb Claude and fake tool-mode adapters plus replay recording.
- WPc Comparison runner and report (`make compare-modes`).

Estimate: three builder sessions plus one reviewer each, after the main build is green.

## Step budget in tool mode (REF9)

Tool mode makes one model call per tool call, so the code-mode budget (30 s wall-clock per step, the agent's `limits.max_sdk_calls`) ends live runs early. Each `agent.yaml` may carry a `tool_mode_limits` block (same four fields as `limits`). In tool mode it replaces `limits` for the step wall-clock (no 30 s step cap) and for the run's call count; code mode never reads it. Research and patent use 300 s per step and three times the code-mode call count.

Tool-mode prompts carry `user_request` (the run's message), `user_answers` (answers to earlier questions) and `saved_outputs` (artifact refs saved so far) next to the skill's SKILL.md. Tools whose input schema has a free-form dict field are sent to Claude without `strict`; all others are strict.
