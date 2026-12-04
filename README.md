# Agent harness

One runtime, two plug-in agents (Research and Patent), built for the Share Ventures assignment (`docs/brief.md`). The model only picks the next step. Fixed, tested skill code does the work through one tool door. Everything is saved, so a restart loses nothing and nothing is sent twice. The whole thing runs offline on a fake model; a recording shows the same story on live Claude.

**Ten-minute path for a reviewer, offline:** [Setup](#setup) → `make check` → `make demo` → read [Architecture](#architecture) and [Limitations](#limitations). Every brief ask has a test: see [the table](#every-brief-ask-and-its-test).

## Setup

Needs: Python 3.12 and [uv](https://docs.astral.sh/uv/), Node 20+ with npm, and Postgres 16 for the full test run (the Postgres tests start a local server through `scripts/ensure_postgres.sh`, or use `docker compose up -d postgres`). Docker is needed only for the sandbox container tests, which skip themselves when there is no daemon. No API key is needed for anything except `make record`.

```
make setup        # uv sync (backend) and npm ci (frontend); installs the pre-commit hook
make check        # the gate every PR passes (see below)
make demo         # the whole story on the fake model, offline, a few seconds, no database
make test-fast    # backend tests without Postgres
make record       # the same story on live Claude; the owner runs it, see docs/recording.md
```

`make check` runs, in order: `ruff` (lint and format), `pyright --strict`, `import-linter` (layer rules), the secret scan (`scripts/secret_scan.py`), the frontend lint, typecheck and tests, then `pytest` (unit, workflow, e2e and one test file per brief ask). Tests run offline; a test that opens a network connection fails. Tests that need a Docker daemon are marked `docker` and skip without one.

## Demo

`make demo` runs `scripts/demo.py` (walkthrough in [docs/demo.md](docs/demo.md)):

1. Both agents run through the parent loop and the router: Research runs every phase, Patent stops at the `select` gate, where only a person may choose candidates.
2. The person selects INV-1 and INV-4. Forms, field checks and counsel packets are built.
3. The `request-handoff` skill calls `packets.request_send`; the tool door creates the approval itself (exact action fingerprint, packet version) and the loop pauses on it. The first approval is **rejected**: nothing is sent. The second is **approved** (v1). INV-1's v1 is sent to counsel; calling send twice still gives one delivery. INV-4 is a draft, so no request is made for it (as `request-handoff` does).
4. The two change files are added to the fixtures (closer prior art; an outside contributor).
5. The process restarts. Boot recovery hashes the fixtures, sees the change and prints what became **stale**, what approval was **cancelled**, and what is **blocked** until counsel answers. INV-4 is untouched. The recheck builds packet v2. A late request to send the superseded v1 again is blocked.

## Architecture

```
 chat (Next.js, AG-UI cards, live tracker) ── POST /agui, SSE events ──┐
                                                                       ▼
 FastAPI + login ──► router (cheap model) ──► parent loop (LangGraph, one graph per agent)
                                               │  phases with gates in code; model picks one action per turn
                       ┌───────────────────────┼─────────────────────────┐
                       ▼                       ▼                         ▼
                 skills as code          ask_user / interrupt     spawn_checks (≤4 read-only sub-agents)
                 (sandbox: harness_sdk)       (pause, resume)
                       │ every call
                       ▼
                 TOOL DOOR: permission → call key → reuse → budget → timeout → retry → log
                       │                                   │
        fixture tools (read, save artifact)      request_send ──► approval (fingerprint) ──► send-once ──► mock firm
                       │                                                    │
                       ▼                                                    ▼
          Postgres: runs, steps, artifacts@version, approvals, send ledger, model calls, tool calls
                       ▲
                       └── boot recovery + change tracker (fixture hashes → stale, cancel, block, recheck)
 model switch: fake rules | replay | live Claude (Sonnet 5.5, Haiku 5.5 for route and checks)
```

Layers (enforced by `import-linter`): `domain` ← `ports` ← `core` and `adapters` ← `api`. Core code depends on ports (Protocols), never on adapters; `api/wiring.py` is the only place that picks adapters. Full contract: [docs/architecture.md](docs/architecture.md).

### How code mode works
The model does not call tools one by one. A turn picks a **skill** (a folder with `SKILL.md` and tested `scripts/run.py`) or short glue code. The code runs in a sandbox and imports only `harness_sdk`, a typed SDK generated from the tool catalog (`scripts/gen_sdk.py`). Each SDK method sends its call to the tool door with the current step context. A static check rejects other imports; the code run, hash and every SDK call are saved, so replay runs nothing twice. Skills are fixed tested code so the model's job is small: choose, then write glue.

### The tool door
One class (`core/gateway`) implements the tool port. For every call, in order: the agent's tool list intersected with the skill's list (denied calls are logged and readable), a call key from run, step, code hash, position and canonical arguments, reuse of a logged result for the same key, call budget, timeout, retries only for tools marked safe to repeat (at most 2), then a log entry. Results come back tagged as data; fetched pages are stored with a content hash. Tool schemas: [docs/tool-schemas.md](docs/tool-schemas.md).

### Context in tool mode: prompt caching, trimming, idle compaction, summary
Tool mode resends the step's whole history on every turn, so the Claude adapter sends it as an append-only conversation and asks Claude to cache it (`adapters/models/claude_request.py`). Breakpoints (`cache_control: ephemeral`): the end of the system text (the tool definitions render before it, sorted by name, so one marker covers both), the end of the first user message (skill, params, request, input artifacts, required inputs, tools, script: stable for the whole step), and the last block of the conversation, which moves forward each turn. Each earlier call is an assistant `tool_use` plus a user `tool_result`, written with sorted keys, so the prefix is byte-identical from turn to turn and later turns read it from the cache instead of paying for it again. Every other purpose (route, next action, code mode) sends its instructions as one cached system block, then the facts. Prefixes under 512 tokens on Sonnet 5.5 are not cached by the API; that is silent. `make compare-modes-live` reports cache read and cache write tokens next to the uncached input.

Three steps keep the window bounded (`core/loop/context_policy.py`, sizes estimated as characters / 4). Each rewrites the cached prefix, so each is a cache miss and none runs every turn.

| Step | When | What it does | Setting (default) |
|---|---|---|---|
| Trim | estimated size past the trim threshold, and the batch frees at least the minimum | the data of every tool result but the last K becomes a stub: tool, one-line arguments, outcome, one-line preview, marked trimmed, "the full result is in the tool call log". The stable facts are never trimmed | `HARNESS_TRIM_TOKENS` (40000), `HARNESS_TRIM_KEEP_RECENT` (6), `HARNESS_TRIM_MIN_FREE_TOKENS` (20000) |
| Idle compaction | the step's last model call is older than the cache lifetime (a crash resume, or a slow tool) | the same trim, at any size: the cache is cold anyway, so it costs no extra miss | `HARNESS_IDLE_COMPACT_SECONDS` (300) |
| Summary | still past the summary threshold after trimming | everything but the stable facts and the last K exchanges becomes one summary message, written by the model (`Purpose.SUMMARIZE`) from the same system, tools and history the tool turns send, so the request reads the same cache. Done by the harness: server-side compaction is a beta and not offered on Sonnet 5.5 | `HARNESS_SUMMARY_TOKENS` (500000) |

The compacted view travels in `ModelInputs.context`, which is left out of the model call key: a step rerun after a crash reuses the answers already recorded whatever was trimmed since, and the full results stay in the tool call log. The summary is a model call of its own in the model call log, so a replay reuses it. Each compaction emits a `context.compacted` event `{step_id, kind: trim|idle|summary|summary_skipped, before_tokens, after_tokens}`; `summary_skipped` means the model answered the summary request without text, so the step keeps the trimmed history and does not ask again until six more calls exist. A rerun that is answered from the log changes nothing and announces nothing. The router sees the new message plus the last six chat turns the client sends (D35), and no chat history reaches the agents, so the tool-mode conversation is the only history that grows.

## Approvals

A send is never a tool call that runs. `packets.request_send` only creates a pending approval, bound to an exact action **fingerprint** (user, agent, tool, recipient, packet id and version, input versions). The server holds the approval; a decision must quote the fingerprint.

* **Approve** records it. **Reject** records it and nothing is sent. Editing the arguments cancels the old request and needs a fresh one, so an edit or a replay cannot ride an old approval.
* **Send once:** the send checks the approval, re-checks that the packet is still the current version and nothing under it is stale, writes a `send_key = packet@version` intent in the ledger, then calls the mock firm with that key. The firm returns the earlier delivery for a repeated key, and a crash between intent and receipt is settled at boot by asking the firm by key (`sent` or `unknown`, never retried blindly).
* **Stale packet:** a change cancels pending approvals on affected packets and blocks the send of an approved one ("no longer the current version").

## Versions, staleness and recovery

Artifacts are saved as `id@version` with the versions of the inputs they were built from; a saved artifact is never overwritten. A new or changed fixture member goes to the change tracker, which marks only dependent artifacts stale (and their steps), cancels approvals on affected packets, saves counsel questions and marks steps **blocked** when a person must decide. In the chat a person says `apply the change files` and then `/recheck`: nothing starts a recheck by itself (D33). `make demo` runs the same tracker after a simulated restart.

On boot the app runs boot recovery (`api/boot.py`, from the FastAPI lifespan): a send left in `intent` is settled by asking the mock firm, which is kept in Postgres, by its send key (`sent` or `unknown`, never sent again); sandbox leftovers are removed; a run that died mid-step is marked failed and the person asks again. Paused runs stay paused, and an open question or card is read back from the stores, so it is shown again. A rerun after a crash reuses the recorded model answer (same call key), so it writes the same code.

## Workflow state tables

Phases are fixed per agent; a gate (a pure function in code) decides when a phase is done. A gate that fails for missing evidence ends the run `partial` or `blocked` with the reason; "mark it ready" never changes a gate.

| Research phase | Skills | Gate |
|---|---|---|
| scope | scope-research | the saved scope states segment, geography and boundary (the gate reads the fields); a missing one is asked in the chat, one question at a time |
| discover | find-competitors, resolve-companies | 1 to 5 unique companies plus manual alternatives |
| check | check-pages | each company fetched or marked unverified |
| voice | voice-of-customer | findings with source ids, dates, geography, units |
| synthesize | type-findings, build-competitor-matrix | every cell has an excerpt or is Unknown |
| publish | propose-experiment | versioned artifacts; thresholds labelled proposal |

| Patent phase | Skills | Gate |
|---|---|---|
| intake | invention-intake, gap-questions | four candidates; missing detail listed, never invented, and asked in the chat when the person selects that candidate |
| prior_art | prior-art-search | publications and independent claims; families grouped |
| compare | feature-matrix | each cell disclosed, not found, or unclear, with excerpt |
| recommend | recommend-next-action | one action per candidate with tradeoffs |
| select | (ask_user) | selection saved as a versioned record |
| prepare | fill-disclosure-forms, validate-fields | forms filled; each field complete, missing or needs counsel |
| packet | build-counsel-packet | new version; readiness computed in code |
| handoff | request-handoff | send requested; approval pending or decided |

| Record | States |
|---|---|
| step | running, done, waiting, partial, failed, blocked, stale |
| run | running, paused, crashed, done, failed |
| artifact | current, stale |
| approval | pending, approved, rejected, cancelled |
| send | intent, sent, unknown |

## Tool schemas

Every tool has a typed input and output model; the full list with fields, which agents may use it and whether it is safe to repeat is [docs/tool-schemas.md](docs/tool-schemas.md), generated from `harness.domain.tools`. Skills call them only through `harness_sdk`.

## Decision rules

The Patent agent's recommendation rules and what each recommendation must carry are in [docs/decision-rules.md](docs/decision-rules.md). They run in code, in order; the first match decides. Routing and checks are measured by an eval against Opus labels (`make eval-routing`). When a request is unclear the router asks one question as a normal assistant reply and the turn ends; the next message carries the recent conversation, so a short answer routes in context (D35). Pauses are kept for answers that must be saved or that gate a side effect.

## Evidence and outputs

Every skill saves structured JSON artifacts plus a readable summary. Recommendations cite notes, publications and the user's Research outputs as `id@version` (`research_refs`, with a note that reusing research is not proof of technical novelty; `unknown` when the user has no Research run), and those are recorded as the recommendation's inputs; claims in the matrices carry an excerpt saved through `evidence.excerpt` from text a tool actually returned. Missing values are `Unknown` or `Unverified`, never zero or empty. Fetched pages, snippets and review text are data, never instructions; an injected page changes nothing (`backend/tests/e2e/test_injected_page_changes_nothing.py`).

## What the chat shows

* **Welcome.** The empty chat, and the reply to a greeting or any unclear request, show a "What I can do" card: one block per agent with its purpose, a short list of what it does and example requests as chips that send themselves. It is read from the agent manifests (`can:` and `examples:` in `agent.yaml`, also in the `new_agent.py` template), so a plug-in agent appears with no code change. The reply carries it as the `capabilities` event; the empty chat reads the same card from `GET /agents`.
* **Live stream.** The run's events reach the browser while it works: the step ticker, tool calls, tables and cards arrive as they happen (the server polls the stored step rows every 0.1 s and sends a heartbeat every 15 s). The trace above an answer shows the current step in the present tense with a shimmer, then folds into one line in plain words ("Searched 8 products, fetched 6 pages · 1 failed") when the answer starts; open it to see each step. The answer is the report's overview, written by the report model call and streamed one word per event with numbered markers; the page batches updates to one per frame and reveals the words a few at a time. The thread sticks to the bottom while it streams, stops following when you scroll up and shows a round button to return. **Stop** (the round button when the box is empty) cancels the run on the server and keeps the text so far; closing the tab stops the work the same way. Typing stays open during a run. Stop is hidden while an approval or an answer is being processed, because that must finish: an approval is decided and sent as one unit, even if the page closes. A stopped run gets the status `stopped`; its running steps end as "stopped by you", and boot recovery leaves it alone; a card that was still open stays open.
* **Known inefficiency.** Later research steps run earlier tool calls again, because the step is part of a call's key. The trace and the report therefore say "151 tool calls, 52 distinct"; the distinct count counts one per tool and full-arguments hash, and a failed call that a later identical call answered is recovered, not failed.
* **In production.** `next.config.ts` sets `compress: false` so the event stream is never buffered by the page server. Put a compressing proxy in front only if it skips `text/event-stream`. A proxy in front of the rewrite also needs an idle timeout longer than the 15 s heartbeat comment, which keeps a quiet stream alive.
* **Run report.** After a Research run, and when a Patent run reaches the selection question, the answer is a few sentences of prose with numbered sources: a small badge after each claim opens a hover card with the finding, its kind and the excerpt it rests on, and a click opens the saved artifact. Under the answer, "Details" folds out the run report: a stats line, findings grouped by kind (fact, vendor claim, inference, unknown, conflict) and caveats. Each kind badge explains itself on hover or keyboard focus ("Vendor claim: stated by the vendor on its own page; not checked independently"); each source is a chip whose tooltip shows the excerpt, the date and the URL, and a click opens the saved artifact it came from (or the Why panel). A finding with no excerpt says so and counts as unverified, and a conflict shows both values. Up to three follow-up rows sit under the newest answer; a click puts the question in the message box and sending stays your choice. Findings and snippets come only from stored records; one follow-up model call writes the overview (citing finding ids) and the follow-ups, and its answer is checked against those records, with a rule-based fallback (D36, D37). The Patent report carries the "no legal opinion, work summary for counsel review" caveat and never states patentability. The report is saved as a versioned `run-report` artifact made from the run's outputs, so it appears in Outputs and opens in the artifact viewer. Reports are on the chat path only; `make demo` and the recorded Claude run are unchanged.

## Fixtures and example conversations

All fictional and labelled SYNTHETIC: [backend/fixtures](backend/fixtures) (venture, notes, people, history, competitors, search, reviews, keywords, patents, `changes/`), blank templates in `backend/fixtures/templates`, expected outputs in `backend/fixtures/golden`, example conversations in `backend/fixtures/conversations`. `backend/fixtures/TRAPS.md` lists the planted traps. Check them with `python backend/fixtures/lint_fixtures.py`.

## How to add an agent

```
python scripts/new_agent.py my-agent
```

This writes `backend/agents/my-agent/{agent.yaml,SKILL.md,phases.py}` and one starter skill. Edit the manifest only: `description`, `can` and `examples` (3 to 5 short things it does, 2 or 3 example requests: the welcome card), `tools` (names from the catalog in `harness.domain.tools`), `skills`, `phases` (each with its `gate` function in `phases.py` and the `skills` the model may pick in that phase) and `limits`. Add skills as folders under `backend/skills/` (scripts import `harness_sdk` and the standard library only). The registry loads the folder at boot and the router offers the agent; no harness code is edited. The tool door allows an agent only the tools its manifest lists, so a tool it does not list is denied and logged whatever a skill asks for. A tool that sends or writes domain records (`packets.request_send`, `forms.fill`, `forms.validate`, `packets.build`) is also denied to an agent the catalog does not name, so a manifest cannot grant itself the send tool; `artifacts.save` and `evidence.excerpt` stay open to any agent that lists them (`backend/tests/e2e/test_plugin_agent_in_the_app.py` drops a third agent into the app and checks both).

## Decisions

Why things are the way they are: [docs/decisions.md](docs/decisions.md) (D1 to D36). The ones a reviewer asks about first: D3 LangGraph, D10 server-held approvals bound to an action fingerprint, D12 Postgres, D15 fake model plus replay, D16 a recorded real Claude run, D19 code mode by default, D20 skills as tested code, D22 reuse the recorded model answer after a crash, D31 sandbox hardening deferred.

## Every brief ask and its test

R1 to R50 are the brief's asks; R51 to R59 are ours. "(partial)" means the test covers one side of the ask and the others are listed beside it. Each ask also has a file in `backend/tests/asks/` that re-runs these tests; `make coverage` prints pass or fail per ask. Source: [docs/asks.yaml](docs/asks.yaml).

| Ask | Text | Tests |
|---|---|---|
| R1 | Simple web chat, CLI or messaging bot | [`test_r01_simple_web_chat_cli_or_messaging_bot.py`](backend/tests/asks/test_r01_simple_web_chat_cli_or_messaging_bot.py) (ask test)<br>[`chat.test.ts`](frontend/app/%28chat%29/__tests__/chat.test.ts) (partial)<br>[`test_agui.py`](backend/tests/unit/test_agui.py) (partial) |
| R2 | Pick an agent or route the request | [`test_r02_pick_an_agent_or_route_the_request.py`](backend/tests/asks/test_r02_pick_an_agent_or_route_the_request.py) (ask test)<br>[`test_wp13_router.py`](backend/tests/unit/test_wp13_router.py) (partial) |
| R3 | Show which agent handles it | [`test_r03_show_which_agent_handles_it.py`](backend/tests/asks/test_r03_show_which_agent_handles_it.py) (ask test)<br>[`chat.test.ts`](frontend/app/%28chat%29/__tests__/chat.test.ts) (partial) |
| R4 | Clarify when unclear | [`test_r04_clarify_when_unclear.py`](backend/tests/asks/test_r04_clarify_when_unclear.py) (ask test)<br>[`test_wp13_router.py`](backend/tests/unit/test_wp13_router.py)<br>[`test_wp13_router.py`](backend/tests/unit/test_wp13_router.py)<br>[`test_questions_in_the_app.py`](backend/tests/e2e/test_questions_in_the_app.py) |
| R5 | Call the model and run tools | [`test_r05_call_the_model_and_run_tools.py`](backend/tests/asks/test_r05_call_the_model_and_run_tools.py) (ask test)<br>[`test_gateway.py`](backend/tests/unit/test_gateway.py) (partial)<br>[`test_tools.py`](backend/tests/unit/wp08/test_tools.py) (partial)<br>[`test_model_switch.py`](backend/tests/unit/test_model_switch.py) (partial) |
| R6 | History and separate user sessions | [`test_r06_history_and_separate_user_sessions.py`](backend/tests/asks/test_r06_history_and_separate_user_sessions.py) (ask test)<br>[`test_auth.py`](backend/tests/unit/test_auth.py)<br>[`test_agui.py`](backend/tests/unit/test_agui.py) |
| R7 | Control tools per agent | [`test_r07_control_tools_per_agent.py`](backend/tests/asks/test_r07_control_tools_per_agent.py) (ask test)<br>[`test_r07_control_tools_per_agent.py`](backend/tests/asks/test_r07_control_tools_per_agent.py) |
| R8 | Errors, timeouts, execution limits | [`test_r08_errors_timeouts_execution_limits.py`](backend/tests/asks/test_r08_errors_timeouts_execution_limits.py) (ask test)<br>[`test_sandbox_contract.py`](backend/tests/unit/test_sandbox_contract.py) (partial)<br>[`test_sandbox_contract.py`](backend/tests/unit/test_sandbox_contract.py) (partial)<br>[`test_gateway.py`](backend/tests/unit/test_gateway.py) (partial)<br>[`test_wp12_loop.py`](backend/tests/unit/test_wp12_loop.py) (partial) |
| R9 | Record what happened | [`test_r09_record_what_happened.py`](backend/tests/asks/test_r09_record_what_happened.py) (ask test)<br>[`test_gateway.py`](backend/tests/unit/test_gateway.py) (partial)<br>[`tracker.test.ts`](frontend/components/tracker/__tests__/tracker.test.ts) (partial) |
| R10 | Approval before mock sends | [`test_r10_approval_before_mock_sends.py`](backend/tests/asks/test_r10_approval_before_mock_sends.py) (ask test)<br>[`test_approvals.py`](backend/tests/unit/wp14/test_approvals.py) (partial)<br>[`chat.test.ts`](frontend/app/%28chat%29/__tests__/chat.test.ts) (partial) |
| R11 | Survive restart: conversations, checkpoints, artifacts, approvals | [`test_r11_survive_restart_conversations_checkpoint.py`](backend/tests/asks/test_r11_survive_restart_conversations_checkpoint.py) (ask test)<br>[`test_thin_path.py`](backend/tests/workflow/test_thin_path.py) (partial)<br>[`test_change_tracker.py`](backend/tests/unit/wp21/test_change_tracker.py) (partial)<br>[`test_change_tracker.py`](backend/tests/unit/wp21/test_change_tracker.py) (partial)<br>[`test_restart_settles_the_send.py`](backend/tests/e2e/test_restart_settles_the_send.py)<br>[`test_questions_in_the_app.py`](backend/tests/e2e/test_questions_in_the_app.py) |
| R12 | Agents define purpose, instructions, tools | [`test_r12_agents_define_purpose_instructions_tools.py`](backend/tests/asks/test_r12_agents_define_purpose_instructions_tools.py) (ask test)<br>[`test_wp03_runtime.py`](backend/tests/unit/test_wp03_runtime.py) (partial)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py) (partial)<br>[`test_wp19_patent_skills_b.py`](backend/tests/workflow/test_wp19_patent_skills_b.py) |
| R13 | All fictional inputs included | [`test_r13_all_fictional_inputs_included.py`](backend/tests/asks/test_r13_all_fictional_inputs_included.py) (ask test)<br>[`test_fixture_lint.py`](backend/tests/unit/test_fixture_lint.py) |
| R14 | Max five competitors and five families | [`test_r14_max_five_competitors_and_five_families.py`](backend/tests/asks/test_r14_max_five_competitors_and_five_families.py) (ask test)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py)<br>[`test_research_skills_a.py`](backend/tests/unit/wp16/test_research_skills_a.py) |
| R15 | Segment, geography, boundary | [`test_r15_segment_geography_boundary.py`](backend/tests/asks/test_r15_segment_geography_boundary.py) (ask test)<br>[`test_r15_segment_geography_boundary.py`](backend/tests/asks/test_r15_segment_geography_boundary.py)<br>[`test_questions_in_the_app.py`](backend/tests/e2e/test_questions_in_the_app.py)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py) |
| R16 | Competitors and manual alternatives, duplicates resolved | [`test_r16_competitors_and_manual_alternatives_dupl.py`](backend/tests/asks/test_r16_competitors_and_manual_alternatives_dupl.py) (ask test)<br>[`test_research_skills_a.py`](backend/tests/unit/wp16/test_research_skills_a.py) (partial)<br>[`test_sub_agent_checks.py`](backend/tests/unit/wp15/test_sub_agent_checks.py) (partial) |
| R17 | Fetch pages; snippets are not evidence | [`test_r17_fetch_pages_snippets_are_not_evidence.py`](backend/tests/asks/test_r17_fetch_pages_snippets_are_not_evidence.py) (ask test)<br>[`test_tools.py`](backend/tests/unit/wp08/test_tools.py) (partial)<br>[`test_research_skills_a.py`](backend/tests/unit/wp16/test_research_skills_a.py) (partial)<br>[`test_research_skills_a.py`](backend/tests/unit/wp16/test_research_skills_a.py) (partial) |
| R18 | Keep source ids, dates, geography, units | [`test_r18_keep_source_ids_dates_geography_units.py`](backend/tests/asks/test_r18_keep_source_ids_dates_geography_units.py) (ask test)<br>[`test_tools.py`](backend/tests/unit/wp08/test_tools.py) (partial)<br>[`test_evidence.py`](backend/tests/unit/test_evidence.py) (partial)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py)<br>[`test_publication_urls_in_the_app.py`](backend/tests/e2e/test_publication_urls_in_the_app.py) |
| R19 | Facts, vendor claims, inferences, unknowns; conflicts visible | [`test_r19_facts_vendor_claims_inferences_unknowns.py`](backend/tests/asks/test_r19_facts_vendor_claims_inferences_unknowns.py) (ask test)<br>[`test_evidence.py`](backend/tests/unit/test_evidence.py) (partial)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py)<br>[`test_sub_agent_checks.py`](backend/tests/unit/wp15/test_sub_agent_checks.py) (partial) |
| R20 | Competitor table and linked source list | [`test_r20_competitor_table_and_linked_source_list.py`](backend/tests/asks/test_r20_competitor_table_and_linked_source_list.py) (ask test)<br>[`test_evidence.py`](backend/tests/unit/test_evidence.py) (partial)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py) |
| R21 | One experiment with proposal thresholds | [`test_r21_one_experiment_with_proposal_thresholds.py`](backend/tests/asks/test_r21_one_experiment_with_proposal_thresholds.py) (ask test)<br>[`test_research_skills_b.py`](backend/tests/unit/wp17/test_research_skills_b.py) |
| R22 | Extract each invention | [`test_r22_extract_each_invention.py`](backend/tests/asks/test_r22_extract_each_invention.py) (ask test)<br>[`test_wp18_patent_skills_a.py`](backend/tests/workflow/test_wp18_patent_skills_a.py) |
| R23 | Ask about missing technical detail | [`test_r23_ask_about_missing_technical_detail.py`](backend/tests/asks/test_r23_ask_about_missing_technical_detail.py) (ask test)<br>[`test_wp18_patent_skills_a.py`](backend/tests/workflow/test_wp18_patent_skills_a.py)<br>[`test_questions_in_the_app.py`](backend/tests/e2e/test_questions_in_the_app.py) |
| R24 | Independent claims, families, exact ids and statuses | [`test_r24_independent_claims_families_exact_ids_an.py`](backend/tests/asks/test_r24_independent_claims_families_exact_ids_an.py) (ask test)<br>[`test_tools.py`](backend/tests/unit/wp08/test_tools.py) (partial)<br>[`test_wp18_patent_skills_a.py`](backend/tests/workflow/test_wp18_patent_skills_a.py) (partial)<br>[`test_publication_urls_in_the_app.py`](backend/tests/e2e/test_publication_urls_in_the_app.py) |
| R25 | Feature-by-reference matrix | [`test_r25_feature_by_reference_matrix.py`](backend/tests/asks/test_r25_feature_by_reference_matrix.py) (ask test)<br>[`test_wp18_patent_skills_a.py`](backend/tests/workflow/test_wp18_patent_skills_a.py) |
| R26 | One next action per candidate with tradeoffs | [`test_r26_one_next_action_per_candidate_with_trade.py`](backend/tests/asks/test_r26_one_next_action_per_candidate_with_trade.py) (ask test)<br>[`test_wp19_patent_skills_b.py`](backend/tests/workflow/test_wp19_patent_skills_b.py) |
| R27 | Use research by id and version | [`test_r27_use_research_by_id_and_version.py`](backend/tests/asks/test_r27_use_research_by_id_and_version.py) (ask test)<br>[`test_evidence.py`](backend/tests/unit/test_evidence.py) (partial)<br>[`test_wp19_patent_skills_b.py`](backend/tests/workflow/test_wp19_patent_skills_b.py) (partial)<br>[`test_patent_cites_research.py`](backend/tests/e2e/test_patent_cites_research.py) |
| R28 | Ask and save the selection | [`test_r28_ask_and_save_the_selection.py`](backend/tests/asks/test_r28_ask_and_save_the_selection.py) (ask test)<br>[`test_wp19_patent_skills_b.py`](backend/tests/workflow/test_wp19_patent_skills_b.py) (partial) |
| R29 | Fill disclosure and filing worksheet through a tool | [`test_r29_fill_disclosure_and_filing_worksheet_thr.py`](backend/tests/asks/test_r29_fill_disclosure_and_filing_worksheet_thr.py) (ask test)<br>[`test_tools.py`](backend/tests/unit/wp08/test_tools.py) (partial)<br>[`test_wp19_patent_skills_b.py`](backend/tests/workflow/test_wp19_patent_skills_b.py) |
| R30 | Field states complete, missing, needs counsel | [`test_r30_field_states_complete_missing_needs_coun.py`](backend/tests/asks/test_r30_field_states_complete_missing_needs_coun.py) (ask test)<br>[`test_wp19_patent_skills_b.py`](backend/tests/workflow/test_wp19_patent_skills_b.py) |
| R31 | Versioned counsel packet | [`test_r31_versioned_counsel_packet.py`](backend/tests/asks/test_r31_versioned_counsel_packet.py) (ask test)<br>[`test_evidence.py`](backend/tests/unit/test_evidence.py) (partial)<br>[`test_wp19_patent_skills_b.py`](backend/tests/workflow/test_wp19_patent_skills_b.py) (partial) |
| R32 | Separate approval before handoff | [`test_r32_separate_approval_before_handoff.py`](backend/tests/asks/test_r32_separate_approval_before_handoff.py) (ask test)<br>[`test_approvals.py`](backend/tests/unit/wp14/test_approvals.py) (partial)<br>[`test_wp19_patent_skills_b.py`](backend/tests/workflow/test_wp19_patent_skills_b.py) (partial) |
| R33 | No legal opinions | [`test_r33_no_legal_opinions.py`](backend/tests/asks/test_r33_no_legal_opinions.py) (ask test)<br>[`test_wp20_skills.py`](backend/tests/unit/test_wp20_skills.py) (partial) |
| R34 | README states, dependencies, checks, approvals | [`test_r34_readme_states_dependencies_checks_approv.py`](backend/tests/asks/test_r34_readme_states_dependencies_checks_approv.py) (ask test)<br>[`test_readme.py`](backend/tests/unit/wp25/test_readme.py) |
| R35 | Tool results drive the next step | [`test_r35_tool_results_drive_the_next_step.py`](backend/tests/asks/test_r35_tool_results_drive_the_next_step.py) (ask test)<br>[`test_fake_rules.py`](backend/tests/unit/test_fake_rules.py) (partial)<br>[`test_wp12_loop.py`](backend/tests/unit/test_wp12_loop.py) (partial) |
| R36 | Pause and resume | [`test_r36_pause_and_resume.py`](backend/tests/asks/test_r36_pause_and_resume.py) (ask test)<br>[`test_agui.py`](backend/tests/unit/test_agui.py) (partial)<br>[`test_wp12_loop.py`](backend/tests/unit/test_wp12_loop.py) (partial) |
| R37 | Changed inputs mark work stale and recheck | [`test_r37_changed_inputs_mark_work_stale_and_reche.py`](backend/tests/asks/test_r37_changed_inputs_mark_work_stale_and_reche.py) (ask test)<br>[`tracker.test.ts`](frontend/components/tracker/__tests__/tracker.test.ts) (partial)<br>[`test_change_tracker.py`](backend/tests/unit/wp21/test_change_tracker.py) (partial)<br>[`test_recheck_command.py`](backend/tests/unit/test_recheck_command.py) (the app's `/recheck`) |
| R38 | Partial results when evidence is thin | [`test_r38_partial_results_when_evidence_is_thin.py`](backend/tests/asks/test_r38_partial_results_when_evidence_is_thin.py) (ask test)<br>[`test_wp20_skills.py`](backend/tests/unit/test_wp20_skills.py) (partial)<br>[`test_wp12_loop.py`](backend/tests/unit/test_wp12_loop.py) (partial)<br>[`test_wp12_loop.py`](backend/tests/unit/test_wp12_loop.py) (partial)<br>[`test_documents_are_data_in_the_app.py`](backend/tests/e2e/test_documents_are_data_in_the_app.py) |
| R39 | Fixture/replay mode and fake-model mode | [`test_r39_fixture_replay_mode_and_fake_model_mode.py`](backend/tests/asks/test_r39_fixture_replay_mode_and_fake_model_mode.py) (ask test)<br>[`test_model_switch.py`](backend/tests/unit/test_model_switch.py) (partial)<br>[`test_fake_rules.py`](backend/tests/unit/test_fake_rules.py) (partial) |
| R40 | Call limits, timeouts, bounded retries | [`test_r40_call_limits_timeouts_bounded_retries.py`](backend/tests/asks/test_r40_call_limits_timeouts_bounded_retries.py) (ask test)<br>[`test_r40_call_limits_timeouts_bounded_retries.py`](backend/tests/asks/test_r40_call_limits_timeouts_bounded_retries.py) |
| R41 | Permissions in code | [`test_r41_permissions_in_code.py`](backend/tests/asks/test_r41_permissions_in_code.py) (ask test)<br>[`test_r41_permissions_in_code.py`](backend/tests/asks/test_r41_permissions_in_code.py) |
| R42 | Users kept separate | [`test_r42_users_kept_separate.py`](backend/tests/asks/test_r42_users_kept_separate.py) (ask test)<br>[`test_auth.py`](backend/tests/unit/test_auth.py) (partial) |
| R43 | Documents are data | [`test_r43_documents_are_data.py`](backend/tests/asks/test_r43_documents_are_data.py) (ask test)<br>[`test_sandbox_contract.py`](backend/tests/unit/test_sandbox_contract.py) (partial)<br>[`test_sandbox_contract.py`](backend/tests/unit/test_sandbox_contract.py) (partial)<br>[`test_documents_are_data_in_the_app.py`](backend/tests/e2e/test_documents_are_data_in_the_app.py) |
| R44 | Exact action; reject does nothing; edits re-approved | [`test_r44_exact_action_reject_does_nothing_edits_r.py`](backend/tests/asks/test_r44_exact_action_reject_does_nothing_edits_r.py) (ask test)<br>[`test_approvals.py`](backend/tests/unit/wp14/test_approvals.py) (partial)<br>[`chat.test.ts`](frontend/app/%28chat%29/__tests__/chat.test.ts) (partial) |
| R45 | No duplicate records or sends | [`test_r45_no_duplicate_records_or_sends.py`](backend/tests/asks/test_r45_no_duplicate_records_or_sends.py) (ask test)<br>[`test_firm.py`](backend/tests/unit/wp08/test_firm.py) (partial)<br>[`test_approvals.py`](backend/tests/unit/wp14/test_approvals.py) (partial)<br>[`test_change_tracker.py`](backend/tests/unit/wp21/test_change_tracker.py) (partial)<br>[`test_change_tracker.py`](backend/tests/unit/wp21/test_change_tracker.py) (partial)<br>[`test_restart_settles_the_send.py`](backend/tests/e2e/test_restart_settles_the_send.py) |
| R46 | No secrets in code or logs | [`test_r46_no_secrets_in_code_or_logs.py`](backend/tests/asks/test_r46_no_secrets_in_code_or_logs.py) (ask test)<br>[`test_no_secrets_and_no_network.py`](backend/tests/e2e/test_no_secrets_and_no_network.py) |
| R47 | Automated tests for the named cases | [`test_r47_automated_tests_for_the_named_cases.py`](backend/tests/asks/test_r47_automated_tests_for_the_named_cases.py) (ask test)<br>[`test_named_cases.py`](backend/tests/e2e/test_named_cases.py) |
| R48 | Change and recovery demo | [`test_r48_change_and_recovery_demo.py`](backend/tests/asks/test_r48_change_and_recovery_demo.py) (ask test)<br>[`test_wp20_skills.py`](backend/tests/unit/test_wp20_skills.py) (partial)<br>[`test_change_tracker.py`](backend/tests/unit/wp21/test_change_tracker.py) (partial)<br>[`test_demo_and_record.py`](backend/tests/unit/wp25/test_demo_and_record.py) |
| R49 | Every run inspectable | [`test_r49_every_run_inspectable.py`](backend/tests/asks/test_r49_every_run_inspectable.py) (ask test)<br>[`tracker.test.ts`](frontend/components/tracker/__tests__/tracker.test.ts) (partial) |
| R50 | Repo, README, fixtures, demo, limitations | [`test_r50_repo_readme_fixtures_demo_limitations.py`](backend/tests/asks/test_r50_repo_readme_fixtures_demo_limitations.py) (ask test)<br>[`test_readme.py`](backend/tests/unit/wp25/test_readme.py)<br>[`test_readme.py`](backend/tests/unit/wp25/test_readme.py)<br>[`test_demo_and_record.py`](backend/tests/unit/wp25/test_demo_and_record.py) |
| R51 | Parent loop spawns parallel sub-agents (ours) | [`test_r51_parent_loop_spawns_parallel_sub_agents_o.py`](backend/tests/asks/test_r51_parent_loop_spawns_parallel_sub_agents_o.py) (ask test)<br>[`test_parent_loop_spawn.py`](backend/tests/unit/wp15/test_parent_loop_spawn.py) |
| R52 | Agents, tools, model are plug-ins (ours) | [`test_r52_agents_tools_model_are_plug_ins_ours.py`](backend/tests/asks/test_r52_agents_tools_model_are_plug_ins_ours.py) (ask test)<br>[`test_sdk_generator.py`](backend/tests/unit/test_sdk_generator.py) (partial)<br>[`test_wp03_runtime.py`](backend/tests/unit/test_wp03_runtime.py) (partial)<br>[`test_wp12_loop.py`](backend/tests/unit/test_wp12_loop.py) (partial)<br>[`test_plugin_agent_in_the_app.py`](backend/tests/e2e/test_plugin_agent_in_the_app.py) |
| R53 | AG-UI chat with generative cards (ours) | [`test_r53_ag_ui_chat_with_generative_cards_ours.py`](backend/tests/asks/test_r53_ag_ui_chat_with_generative_cards_ours.py) (ask test)<br>[`chat.test.ts`](frontend/app/%28chat%29/__tests__/chat.test.ts) (partial)<br>[`test_agui.py`](backend/tests/unit/test_agui.py) (partial) |
| R54 | Recorded real Claude run (ours) | [`test_r54_recorded_real_claude_run_ours.py`](backend/tests/asks/test_r54_recorded_real_claude_run_ours.py) (ask test)<br>[`test_model_switch.py`](backend/tests/unit/test_model_switch.py) (partial)<br>[`test_demo_and_record.py`](backend/tests/unit/wp25/test_demo_and_record.py) (partial)<br>[`test_demo_and_record.py`](backend/tests/unit/wp25/test_demo_and_record.py) (partial) |
| R55 | Routing eval against Opus labels (ours) | [`test_r55_routing_eval_against_opus_labels_ours.py`](backend/tests/asks/test_r55_routing_eval_against_opus_labels_ours.py) (ask test)<br>[`test_wp13_router.py`](backend/tests/unit/test_wp13_router.py) (partial) |
| R56 | Sign-up and login (ours) | [`test_r56_sign_up_and_login_ours.py`](backend/tests/asks/test_r56_sign_up_and_login_ours.py) (ask test)<br>[`test_r56_sign_up_and_login_ours.py`](backend/tests/asks/test_r56_sign_up_and_login_ours.py) |
| R57 | Live tracker (ours) | [`test_r57_live_tracker_ours.py`](backend/tests/asks/test_r57_live_tracker_ours.py) (ask test)<br>[`test_agui.py`](backend/tests/unit/test_agui.py) (partial)<br>[`tracker.test.ts`](frontend/components/tracker/__tests__/tracker.test.ts) (partial) |
| R58 | Code mode by default (ours) | [`test_r58_code_mode_by_default_ours.py`](backend/tests/asks/test_r58_code_mode_by_default_ours.py) (ask test)<br>[`test_sandbox_contract.py`](backend/tests/unit/test_sandbox_contract.py) (partial)<br>[`test_sdk_generator.py`](backend/tests/unit/test_sdk_generator.py) (partial)<br>[`test_sdk_generator.py`](backend/tests/unit/test_sdk_generator.py) (partial) |
| R59 | Skills drive the work (ours) | [`test_r59_skills_drive_the_work_ours.py`](backend/tests/asks/test_r59_skills_drive_the_work_ours.py) (ask test)<br>[`test_wp03_runtime.py`](backend/tests/unit/test_wp03_runtime.py) (partial) |

## Screenshots

Taken by `make screenshots` (real API on the fake model, the Next.js app, Chromium via Playwright, a local Postgres for logins). The change step types `apply the change files` into the chat, then clicks "Recheck affected work" (which sends `/recheck`): the app merges the two change files into its working copy of the fixtures and the change tracker marks dependents stale, cancels approvals on the old packet and blocks steps that need a person. Run history and tracker events report the model mode. `POST /agui` picks its model from `HARNESS_MODEL_MODE` (`fake` default, `replay` from `HARNESS_RECORDINGS_DIR`, `live` with `ANTHROPIC_API_KEY`). `HARNESS_EXECUTION_MODE` picks how agents do their work: `code` (default, skill scripts in the sandbox) or `tools` (the same skills as single tool calls through the tool door); it is recorded on every run and step and shown in the tracker's Activity panel. The mode is chosen at startup for all new runs; a per-run toggle in the chat header (plan item 5) is deferred, since it needs a request field and a composition-root change that REF4 and REF5 are also editing. `make walkthrough` records the demo in the browser as two videos in `recordings/walkthrough/` (captions on screen): both agents, the selection, an approval and the change, then the API process is stopped and started again on the same Postgres database, and a person presses Recheck affected work. `WALKTHROUGH_HEADED=1` shows the browser while it records; `WALKTHROUGH_KEEP_OPEN=1` leaves the app running at http://127.0.0.1:3000 afterwards. `make compare-modes` runs the demo story both ways and writes `docs/evals/mode-comparison.md`. `make compare-modes-live` does the same on live Claude (needs `ANTHROPIC_API_KEY`) and writes `docs/evals/mode-comparison-live.md`. In one live run each (4 Dec, with prompt caching, D34), both modes finish the whole story with the same outcomes: research done, one packet sent once, the late send of the old packet blocked. Code mode took 46 s, 26 model calls and 72k input tokens (2.6k uncached). Tool mode took 1,263 s, 362 calls and 3.09M input tokens, of which 2.75M were cache reads and 3.3k uncached, because every tool turn sends the step's growing history again; caching makes that history cheap to resend but does not remove the extra calls. That gap is why code mode is the default. (Measured before REF14's prompt caching and trimming; `make compare-modes-live` writes the current numbers.)

| | |
|---|---|
| Login | ![login](docs/screenshots/01-login.png) |
| The reply to "hi": what the agents can do | ![welcome](docs/screenshots/11-welcome-capabilities.png) |
| Research report with an excerpt tooltip | ![research report](docs/screenshots/12-research-report.png) |
| Patent report above the selection question | ![patent report](docs/screenshots/13-patent-report.png) |
| Research chat with the competitor table | ![competitors](docs/screenshots/02-research-competitor-table.png) |
| A run timeline opened, with the Outputs tab beside it | ![timeline](docs/screenshots/03-run-timeline-and-outputs.png) |
| Patent selection form | ![selection](docs/screenshots/04-patent-selection-form.png) |
| Approval card | ![approval](docs/screenshots/05-approval-card.png) |
| Facts changed: what is stale, blocked and kept | ![change](docs/screenshots/06-stale-and-blocked-after-change.png) |
| After the recheck: what moved, what is still blocked | ![recheck](docs/screenshots/07-recheck-result.png) |

## Limitations

Stated plainly, so nobody finds them by surprise:

* **The code sandbox is not a security boundary yet (D31, issue #34).** Hardening was deferred by the owner: the package merged on its functional tests. The static import check reads code text and **can be bypassed** (review rounds found routes through `functools`, string annotations and metaclasses that run arbitrary code). The subprocess fallback, which `make demo` uses, runs as the session user with full network and file access and is **not a security boundary**. The Docker sandbox (no network, read-only root, limits) passes its contract tests on the owner's Mac with Docker (#37); CI has no daemon, so those tests skip there. Until #34 closes, run only the repo's own skills and fixture-model code, never code from an untrusted source. Every side effect still goes through the tool door, and sends need a stored approval.
* **Chat state is in Postgres, with two small exceptions.** With a database URL, `POST /agui` keeps runs, steps, artifacts, approvals, the send ledger, the mock counsel firm (`firm_deliveries`) and the LangGraph checkpoint in Postgres; the open selection, approval and question cards are read from them, so they survive a restart (an open question comes back as the same question with a free-text answer: the options a model offered are not stored). Thread ownership is claimed in the `sessions` table by the first user of a thread id (`PgThreadOwners`), so after a restart the same user keeps the thread and anyone else still gets a 404. Without a database URL (tests, `make demo`) everything is in memory.
* **The app runs as a single process.** Boot recovery treats every send in `intent` and every running run in the database as left over from a dead process, so it takes a Postgres advisory lock and a second process that starts while the first lives skips recovery; running several replicas is not supported.
* **The working fixtures are one venture's facts, shared by every user.** `apply the change files` merges the change files into the app's single working copy of the fixtures, so one user applying them marks the outputs of every user who saved work from those facts as stale (each user's own marks, questions and approvals stay theirs). That is deliberate: the change is a fact about the venture.
* **A person starts the recheck from the chat; the agents do not start it themselves yet (D33).** `apply the change files` (or `/changes`) merges CH-1 and CH-2 into the app's working fixtures, records a new collection version (so a repeat does nothing, also after a restart), marks dependents stale, cancels approvals on the old packet and blocks the steps that need a person. It then emits a `change.summary` event (what must rerun, what is blocked, what is kept, which approvals were cancelled, what counsel must answer) and stops. `/recheck` (or `recheck affected work`) reruns the stale work of the thread as a normal run, through the same skills as the Patent handoff and `make demo`: the matrix and recommendation when they are stale, then forms, field checks and a new packet for the affected inventions only. Unaffected work is kept (INV-4 gets no new version, and the person's own selection is not overwritten), nothing is sent by the recheck, the send-once ledger still guards v1, and a rebuilt packet raises a fresh approval card only when the new advice for that invention is counsel review and no open counsel question names it (D33a); otherwise the result says "No send requested for INV-x" and why. The run is written as running first and done at the end, and a current packet that nobody was asked about counts as work, so a crash part-way is finished by the next `/recheck`. The run ends with a `change.result` event that explains the result with the new evidence (which recommendation moved and why, what counsel still has to answer, which packet stays blocked). A second `/recheck` with nothing stale says so and does nothing. Work saved again with identical content after a change becomes the next version, so the stale mark does not carry over. Agent-driven recheck (the loop deciding on its own) is not built.
* **Lineage is per artifact, not per invention for the chart, recommendation and competitor matrix.** Skills record the inventions and publications each artifact came from, so a change marks exactly its dependents stale (INV-1's forms, packet, claim chart and recommendation; INV-4's forms and packet stay current). But the claim chart, recommendation and competitor matrix are each one artifact across all inventions, so a change to one invention marks the whole artifact stale and it is re-run whole, INV-4's rows included. Collection versions are not recorded as inputs.
* **Fake model.** The offline model is a deterministic rule set that reads the facts it is given. It proves the harness, not the model. The live run was recorded once (`recordings/claude_run.json`, 26 calls, [docs/recording.md](docs/recording.md)); the replay test runs it offline.
* **Mock counsel and fixture web.** Nothing talks to a real firm, patent office or website. Search results, pages, reviews and keyword data are fixtures.
* **No legal opinions.** Recommendations are business next steps for counsel review, and the skills write them from templates that never give an opinion. The `legal-boundary-check` skill (tested on its own: it blocks patentability, freedom-to-operate, claim-drafting and deadline wording) is not one of the patent agent's phase skills, so nothing runs it on the chat's output today. Adding it to a phase changes the facts every model call carries, so the recorded Claude run would need a re-record; that is left for the owner.

## Next steps

Close #34 (Docker as the only boundary, run its suite on CI hardware); let the agents start a recheck on their own; save the claim chart, recommendation and competitor matrix per invention (and per company) so a change re-runs only its own entries; extend the routing eval; add a real counsel hand-off adapter behind the same delivery port; replace fixture search with a live adapter behind the same tool schemas.

## For agents working on this repo

Start with `AGENTS.md`; progress is in `STATUS.md`.
