# Architecture

This is the contract every package builds against. Change it only through the integrator, with owner approval.

## 1. What we are building

One Python runtime (LangGraph 1.2.x) that runs two plug-in agents, a Research Agent and a Patent Agent, for a fictional venture that sells a camera-free room occupancy sensor (60 GHz mmWave radar, office buildings in the US and UK). Agents do their work by running **skills as code** in a locked sandbox. Every tool call goes through **one tool door**. Everything is saved in **Postgres** so a restart loses nothing and sends nothing twice. A web chat with a **live tracker** shows every step as it happens. It all runs offline with no paid keys.

## 2. Repository layout

```
backend/                      Python 3.12, uv project
  src/harness/
    domain/                   pure records, enums, value types. Imports nothing from harness.
    ports/                    typing.Protocol interfaces. Imports domain only.
    core/                     application services (loop, gateway, approvals, changes, recovery,
                              router, skills runtime, sub-agents). Imports domain and ports only.
    adapters/                 implementations of ports: postgres, fixture tools, docker sandbox,
                              model fake/replay/live, auth, mock counsel. Imports domain, ports.
    api/                      FastAPI app, AG-UI endpoint, wiring (composition root). Imports all.
    sdk_runtime/              server side of the code-mode bridge.
  harness_sdk/                generated typed SDK that agent code imports inside the sandbox.
  agents/<name>/              agent.yaml, SKILL.md, phases.py
  skills/<name>/              SKILL.md, scripts/*.py (import harness_sdk only)
  fixtures/                   the synthetic world, labelled SYNTHETIC
  migrations/                 NNNN_<package>.sql, one file per package
  tests/
    unit/  workflow/  e2e/
    asks/                     one file per brief ask (R01..R59), see docs/asks.yaml
frontend/                     Next.js, AG-UI client, chat cards, live tracker
docker-compose.yml            postgres, sandbox image build
Makefile                      make setup | check | test | demo | record
```

### Import rules (enforced by import-linter in `make check`)

| Layer | May import |
|---|---|
| domain | standard library, pydantic |
| ports | domain |
| core | domain, ports |
| adapters | domain, ports, third-party libraries |
| api | everything (composition root only) |
| agents, skills | harness_sdk only |
| harness_sdk | standard library, pydantic |

No module in core may import an adapter. Dependencies are injected in `api/wiring.py`.

## 3. Ports (interfaces)

Exact signatures are fixed in WP00: see `backend/src/harness/ports/` (read it, do not copy it from here). Ports by group:

* Runtime: `ModelPort`, `ToolPort` (the tool door), `SandboxPort`, `SkillsPort`, `AgentRegistry`, `EventSink`, `DeliveryPort` (the mock firm, idempotent by key), `Clock`, `IdFactory`.
* Stores: `RunStore`, `StepStore` (append-only), `CodeRunStore`, `ToolCallLog`, `ModelCallStore`, `ArtifactStore`, `CollectionVersionStore`, `SubtaskStore`, `ApprovalStore`, `SendLedger`.
* `CheckpointStore` exists for the thin path only and is removed in WP12 (LangGraph's saver replaces it).

Rules the signatures carry:
* Tool calls never raise: every call returns a `ToolResult` with a `ToolOutcome` (`ok | denied | failed | timeout | unknown | budget_exhausted | approval_required`) and its `call_key`.
* `SandboxPort.run` never raises for bad code or limits: `CodeRunResult.status` is `ok | failed | limit_exceeded | rejected`, and `calls` keeps every call made before the run stopped. It also takes the run's tool view (`allowed_tools`), `close_run(run_id)` and `cleanup_orphans()`.
* Every store read takes `user_id`. Only `RunStore.list_unfinished`, `SendLedger.list_by_status` (boot recovery) and `CollectionVersionStore` (shared fixtures) are system-wide.

`StepContext` carries `user_id` (a UUID), `run_id`, `thread_id`, `step_id`, `agent`, `phase`, `attempt`, `profile`, plus `call_site` (code hash and call position inside a code run), `parent_step_id`, `subtask_id`, and the tool view (`read_only`, `allowed_tools`) that the door enforces. It is passed explicitly everywhere; nothing reads globals.

Loop contract types live in `harness.domain.loop` and `harness.domain.decisions`: `TurnAction` (`run_skill | run_code | spawn_checks | ask_user | finish_phase`), `AgentManifest`, `SubagentBrief`, and one output schema per model purpose (`OUTPUT_SCHEMAS`). Gate types (`GateInput`, `GateResult`, `GateStatus`) live in `harness_sdk.gates` so that `agents/<name>/phases.py` can import them; the domain re-exports them.

## 4. Records (Postgres, one database)

| Record | Key fields | Written by |
|---|---|---|
| users | FastAPI Users table; owned by WP01, not in migration 0000 | auth |
| sessions | thread_id, user_id, agent, title (null until the first message or a rename), created_at, updated_at, deleted_at (soft delete: hides the chat from its owner's list only) (migration 3401) | api |
| thread_turns | run_id (unique), thread_id, user_id, user_message_id, user_text, items[] (AG-UI events in wire form: the reply text as one message, the cards, a typed answer, an error), created_at, updated_at; ordered by seq (migration 3401) | api (`TurnRecorder`) |
| runs | run_id, thread_id, user_id, agent, status (running, paused, crashed, done, failed) | loop, recovery |
| step_records | append-only; seq, step_id, run_id, thread_id, user_id, phase, skill@version, status, blocker, input_versions, outputs, next_action, attempt, started_at, finished_at, code_hash. A step's state is its latest row | loop, sub-agents, changes, recovery |
| code_runs | code_hash, step_id, run_id, code, status, calls[], result, error | loop, via SandboxPort result |
| tool_calls | call_key, run_id, step_id, tool, args_hash, outcome (enum), result, attempt, position, code_hash, error | gateway |
| model_calls | call_key, run_id, step_id, attempt, purpose, inputs_hash, mode, model, output | model switch |
| artifacts | artifact_id, version, kind, user_id, content, content_hash, status, stale_reason, inputs[] (VersionRef) | skills via SDK |
| collection_versions | collection, version, members[] (id, hash), members_hash; shared, no user_id | recovery, changes |
| sources, excerpts, findings | see docs/process/packages/WP10 | gateway, skills |
| approvals | id, user_id, run_id, thread_id, step_id, agent, tool, recipient, packet_id, packet_version, input_versions, action, fingerprint, status, decided_by, decided_at, edited_args | approvals |
| send_records | send_key, approval_id, packet_ref, status (intent, sent, unknown), delivery_id, created_at, updated_at | gateway |
| subtasks | subtask_id (hash of the brief), run_id, parent_step_id, brief, status, result | loop |
| selections, form_fields, counsel_packets | see WP19; form_fields is keyed by (form_id, packet_version, name); packet readiness is an enum | patent skills |
| LangGraph checkpoints | AsyncPostgresSaver tables, durability="sync" | LangGraph |
| run_checkpoints | thin path only; dropped in WP12 | spine |

Every row that belongs to a person carries `user_id` (uuid, indexed). Rows hold no foreign key to `users` until WP01 adds one. Every read filters by it. There is no query path without a user.

Status values are fixed enums in `domain`: `StepStatus = done | running | blocked | stale | waiting | partial | failed`.
Missing values are typed: a field is `Known[T] | Unknown | Unverified`. Nothing aggregates an Unknown as zero.

## 5. The parent loop and phases

Each agent declares fixed phases with a **gate** (a pure function in code) that decides when the phase is complete. Inside a phase the parent loop runs turns. Each turn the model picks exactly one action:

| Action | What happens |
|---|---|
| `run_skill(name, args)` | load skill, run its code in the sandbox (code mode, the default) |
| `run_code(code)` | small glue code in the sandbox, for steps no skill covers |
| `spawn_checks(briefs[])` | up to 4 read-only sub-agents via LangGraph `Send` |
| `ask_user(question, schema)` | LangGraph `interrupt`; resumes with the answer |
| `finish_phase()` | runs the gate |

Every turn writes a StepRecord before and after. The tracker shows them live.

### Research Agent phases

| Phase | Skills | Gate (all must hold) |
|---|---|---|
| scope | scope-research | segment, geography and boundary known, or a question is pending |
| discover | find-competitors, resolve-companies | 1 to 5 unique companies plus manual alternatives, duplicates merged |
| check | check-pages (fan-out per company) | each company has a fetched page or is marked unverified |
| voice | voice-of-customer | review and keyword findings saved with source ids, dates, geography, units |
| synthesize | type-findings, build-competitor-matrix | every cell has an excerpt or is Unknown; conflicts kept |
| publish | propose-experiment | artifacts saved with versions; experiment thresholds labelled proposal |

### Patent Agent phases

| Phase | Skills | Gate |
|---|---|---|
| intake | invention-intake, gap-questions | four candidates extracted; missing detail asked, never invented |
| prior_art | prior-art-search (fan-out per family) | publications fetched with independent claims; families grouped, member differences kept |
| compare | feature-matrix | each cell disclosed, not found in text reviewed (scope recorded), or unclear, with excerpt |
| recommend | recommend-next-action | one action per candidate with tradeoffs and what would change it; research cited by id@version |
| select | (ask_user) | selection saved as a versioned record |
| prepare | fill-disclosure-forms, validate-fields | both forms filled per selected candidate; each field complete, missing or needs counsel |
| packet | build-counsel-packet | packet saved with a new version; readiness computed in code, never forced |
| handoff | request-handoff | send requested; approval pending or decided |

A gate that fails because evidence is missing ends the phase as `partial` or `blocked` with the reason. The user saying "mark it ready" never changes a gate.

## 6. Code mode

* Code mode is the default for every tool-using step. The model picks the next skill, writes that step's code from the skill's instructions and the SDK (D40), and the sandbox runs it; the result is checked against the skill's output contract, with feedback for up to three attempts and the tested script as a visible fallback.
* The app, the demo and the recordings run code in the subprocess sandbox: a fresh interpreter with an empty environment, a temp working directory and a static import check. It is not a security boundary (a review probe reached a local socket and files). A Docker sandbox exists (no network, read-only file system except `/tmp`, CPU, memory, wall-clock and SDK-call limits) and passes its contract tests, but running model code in it is out of scope for this submission (D31, D40).
* Before running, the code is checked: only `harness_sdk`, the skill's own scripts and an allow-listed standard library may be imported. No threads, subprocesses, sockets or async.
* `harness_sdk` is generated from the tool definitions. Each method is a stub that sends the call over a local socket to the tool door with the current `StepContext`. The SDK only exposes tools the agent is allowed to use.
* Sends are requests only: `harness_sdk.packets.request_send(...)` returns `approval_required`. The code run ends; the loop pauses on the approval; the actual send happens later in the tool door, outside the sandbox.
* Every code run is saved (code, hash, each SDK call and result). Replay returns the saved calls and result without running anything.
* Fallback: if Docker is unavailable, a locked subprocess runner with an empty environment sits behind the same `SandboxPort`. In this submission the app, the demo and the recordings all use it. Docker is out of scope here and is the first production step (README, known limitations).

### Step output contracts

A skill declares in its `SKILL.md` front matter an `outputs:` list: for each artifact kind it must save, the required top-level `fields`, the `grounded` paths and the named `rules`. A skill without `outputs:` is not checked. The loader reads the list into `Skill.outputs`.

* `fields` are JSON keys the saved content must carry. `shape` is `object` (the default), `list` or `text`. A trailing `*` in `kind` matches a prefix (`invention-record-*`). `required: false` marks a kind the skill saves only in some cases.
* `grounded` lists the paths whose items must carry a source reference or an explicit marker. Each item has a state (`excerpt`, `unverified`, `unknown`, a finding kind) and the state names the keys it needs. A `source_id` must be a page fetched for this user. An `excerpt_id` must be an excerpt saved for this user or returned by `evidence.excerpt` in the run, and it must belong to the item's `source_id` and quote. A marker (`unknown`, `unverified`) needs a `reason`.
* `rules` are small named functions in `core/loop/contract_rules.py`: allowed values, at least one item, no empty strings, no repeats, one row for each invention in the intake records, readiness computed from field statuses, thresholds labelled as proposals, and no legal-opinion words (the same phrase list as `legal-boundary-check`).
* `ContractChecker` (`core/loop/step_checks.py`) reads the artifacts a run saved through the user-scoped artifact store and returns one `CheckFailure` per problem. Each detail names the kind, the item and the fix. Checks never call a model, and `outputs_brief` gives the model the same contract as short text for its step brief. The step loop asks `outputs_brief` for the brief and calls `check` after a run; `NoChecks` is the no-op.

| Skill | Artifact kind | Required fields | Grounding and rules |
|---|---|---|---|
| build-competitor-matrix | `competitor-matrix` | columns, rows, sources | grounded: `rows[]`, `rows[].product\|region\|price\|claim\|sensing`, `rows[].product\|region\|price\|claim\|sensing.values[]`, `sources[]`; rules: min_items, unique, unverified_cells_have_source |
| build-counsel-packet | `counsel_packet` (when saved) | candidate, forms, readiness | grounded: `forms[]`; rules: enum, readiness_from_fields |
| check-pages | `page-check` | a list | grounded: `[]`, `[].pages[]`; rules: enum, company_status_from_pages |
| demo-echo | `demo-note` | none | shape only |
| feature-matrix | `feature-matrix` | rows, unverified_publications | grounded: `rows[]`, `rows[].cells{}` |
| fill-disclosure-forms | `selection` (when saved) | candidates | rules: min_items |
| fill-disclosure-forms | `form` (when saved) | form, fields | rules: no_empty_strings |
| find-competitors | `competitor-leads` | a list | grounded: `[]`; rules: min_items, enum |
| gap-questions | `gap-questions` | questions | grounded: `questions[]`; rules: enum |
| invention-intake | `invention-record-*` | invention_id, title, source, author, note_date, note_version, contributors, business_priority, disclosures, unknowns, problem, mechanism, alternatives | grounded: `unknowns[]`, `disclosures[]`, `business_priority` |
| partial-result-report | `partial-result-report` | status, present, missing | grounded: `missing[]`; rules: enum |
| prior-art-search | `prior-art-families` | families | grounded: `families[]`, `families[].members[]` |
| propose-experiment | `experiment` | label, design, thresholds, thresholds_are | rules: enum, contains, experiment_reading_rules, no_legal_words |
| recommend-next-action | `recommendations` | recommendations, unverified_publications, research_refs, research_note | grounded: `recommendations[]`; rules: min_items, enum, pattern, cites_resolve, unique, covers_intake, unverified_means_more_evidence, no_legal_words |
| request-handoff | `handoff-request` (when saved) | a list | grounded: `[]` |
| resolve-companies | `company-list` | companies, manual_alternatives | grounded: `companies[]`, `manual_alternatives[]`; rules: min_items, unique |
| scope-research | `research-scope` | segment, geography, boundary, questions | grounded: `segment\|geography\|boundary` |
| type-findings | `typed-findings` | findings, conflicts, ignored_instructions, kinds | grounded: `findings[]`, `conflicts[]`, `conflicts[].values[]`; rules: min_items, no_legal_words, value_in_excerpt |
| validate-fields | `field-validation` | none | grounded: `{}`; rules: enum, readiness_from_fields |
| voice-of-customer | `voice-of-customer` | reviews_read, reviews_total, reviews_read_text, review_count_total, review_count_unique, units_preserved, review_findings, keyword_findings, keyword_note | grounded: `review_findings[]`, `review_findings[].reviews[]`, `keyword_findings[]`; rules: min_items_if_read, enum, no_legal_words |

## 7. The tool door

Order for every call: check permission (agent's tool list, intersected with the skill's tool list) → compute call key (run, step, code hash, call position, canonical args) → reuse a logged result for the same key → charge budget → run under timeout → retry only tools marked `safe_to_repeat`, at most 2 times → log the call → return the result tagged as data.

Denied calls are logged and return an error the agent can read. Fetched pages are saved as `sources` with a content hash.

Sends: approval check → re-check the packet is still the current version and nothing it depends on is stale → write `send_records` intent with `send_key = packet_id@version` → call the mock firm with the key → mark sent. The mock firm returns the earlier delivery for a repeated key.

### Tool catalog

| Tool | Kind | Agents |
|---|---|---|
| docs.list, docs.read | read | both |
| products.search | read | research |
| pages.fetch | read (saves source) | research |
| companies.resolve | pure helper | research |
| reviews.query, keywords.query | read | research |
| patents.search, patents.fetch, patents.family | read | patent |
| evidence.excerpt | safe write | both |
| artifacts.save, artifacts.get | safe write, read | both |
| forms.fill, forms.validate | safe write | patent |
| packets.build | safe write | patent |
| packets.request_send | request, needs approval | patent |

Each tool has one definition (name, input model, output model, kind, safe_to_repeat) in `harness/domain/tools.py`. The SDK, the docs (`docs/tool-schemas.md`) and the gateway all read it.

## 8. Model switch

All model calls go through `ModelPort.decide(purpose, ...)`. Purposes: `route`, `next_action`, `extract_invention`, `type_finding`, `verify_results`, `summarize`, `write_code`.

| Mode | Behaviour |
|---|---|
| fake (default, offline) | deterministic rules per purpose that read the facts given; `write_code` returns the skill's tested reference script, so offline runs exercise the agentic path with known code |
| replay | returns a recorded answer by call key; a missing key raises `ReplayMismatch` |
| live | Claude (Sonnet 5.5 for decisions, Haiku 5.5 for route and cheap checks); records if `--record` |

Before calling any mode, the switch checks `model_calls` for the call key `(run, step, attempt, purpose, inputs_hash)`. `attempt` counts deliberate retries only: a step that reruns after a crash keeps its attempt, so the key matches and it reuses its recorded answer and runs the same code again. A deliberate retry bumps `attempt`, so it asks the model again. Tool calls use the same rule, with the call position in the code run in the key.

## 9. Recovery

On boot, before the API accepts requests:
1. Reload agents and skills.
2. Remove leftover sandbox containers.
3. Settle `send_records` in `intent`: ask the mock firm by key; mark `sent` or `unknown` (shown to the user, never retried blindly).
4. Hash every fixture collection; new or changed versions go to the change tracker, which marks dependent artifacts and steps stale, cancels approvals on affected packets, and starts a recheck run for each affected thread.
5. Resume runs that crashed mid-step (LangGraph pending tasks), reusing recorded model answers.
6. Paused runs (waiting for a person) stay paused.

## 10. Events to the chat and tracker (AG-UI)

| Event | Used for |
|---|---|
| TEXT_MESSAGE_START / CONTENT / END | agent replies. A command reply is one CONTENT event. A run's answer (the report overview) is cut into one CONTENT event per word, sent as it is written, so a client appends each delta to its message. The stream stays open while the run works and sends each step row, tool call, table and card as it happens |
| SSE comment `: keep-alive` | sent every 15 s of silence; clients ignore it. The response carries `Cache-Control: no-cache, no-transform` and `X-Accel-Buffering: no` so no proxy holds the stream back |
| CUSTOM `run.stopped` | the run was stopped (`POST /agui/runs/{run_id}/stop`, the Stop button): its work was cancelled, the text sent so far stays, and the run keeps its checkpoint. `{run_id}`; RUN_FINISHED with a success outcome follows |
| TOOL_CALL_* | not sent by the backend; the UI reads `tool.call` instead |
| STATE_SNAPSHOT / STATE_DELTA | the step list (from step_records) |
| CUSTOM `artifact.saved`, `artifact.stale`, `code.started`, `code.finished`, `subagent.*`, `recovery.*` | Outputs and Activity views |
| CUSTOM `tool.call` | one SDK call: call key, step, tool, one-line arguments, outcome (ok, denied, failed, limit) |
| CUSTOM `context.compacted` | tool mode trimmed or summarised old tool results: `{step_id, kind (trim, idle, summary, summary_skipped), before_tokens, after_tokens}`; the Activity tab shows one line ("Trimmed old tool results: 52k to 18k tokens") |
| CUSTOM `route.decided` | which agent the router chose, and why |
| CUSTOM `table.competitors`, `table.recommendations` | the competitor table after research; the advice table before the selection question |
| CUSTOM `capabilities` | with a router clarifying reply: what each agent can do, read from the agent manifests (`can`, `examples`). `{agents: [{name, title, purpose, can, examples}], note}`; the same body is served by `GET /agents` for the empty-chat welcome |
| CUSTOM `report.ready` | after a Research run ends and when a Patent run reaches its selection question: the run report, built from stored records. `{title, agent, overview, findings: [{id, text, kind (fact, vendor_claim, inference, unknown, conflict), sources: [{id, label, excerpt, url, date, artifact}]}], stats: {steps, tool_calls, outputs, unverified}, follow_ups: [{label, prompt}], caveats, citations: [{n, finding_id}]}`. The `overview` is the answer text that was streamed just before it; its `[n]` markers are the `citations`, each naming the finding (and so the sources and excerpts) it rests on, and only stored findings can be named. The chat shows the findings as the answer's expandable details and the follow-ups as rows under it; saved as the `run-report` artifact (announced by `artifact.saved`) |
| CUSTOM `document.ready` | one per document a run wrote or a recheck rebuilt (D38): `{artifact_id, version, title, description, doc_kind (competitor-landscape, invention-review-memo, counsel-packet), subject, agent, status, filename, changed}`. The chat draws a card with Open (the artifact viewer renders the Markdown) and Download (`GET /artifacts/{id}/download?version=N`, `text/markdown`, owner only). A document is the artifact kind `document`: content `{header: {title, agent, doc_kind, subject, description, slug, sources}, markdown}`, inputs the artifacts it was built from. After a recheck the events come before `change.result` |
| CUSTOM `change.summary` | after `/changes`: what the change touched. `{changes, rerun, blocked, kept, approvals_cancelled, counsel_questions, recheck_available}`; every ref is `{id, version, kind, name}` |
| CUSTOM `change.result` | last custom event of a `/recheck`: `{summary, shortlist_changed, still_blocked}`, refs as above |
| RUN_FINISHED with interrupt outcome | question card, approval card |

The tracker loads saved step records first, then subscribes, so a reload or restart shows the full history.

### Documents (D38)

`harness.api.documents` builds three documents from stored artifacts and nothing else: `landscape.py` (Research), `memo.py` and `packet_doc.py` (Patent). `DocumentService.sync(user, thread)` finds the newest saved version of each artifact the thread's steps made or read, builds every document those records allow, saves it through `ArtifactVersioner` (unchanged content and inputs keep the version; a stale source skips the document until it is rebuilt) and writes the `.md` file with `OutputWriter`. It runs after a Research or Patent answer (inside `RunReport.signals`), after the selection builds the packets, and after `/recheck`; the compare-modes script calls it on the demo story's stores, so both execution modes are checked to write the same documents. `narrative.py` validates the optional `summary` and `meaning` paragraphs of the `Purpose.REPORT` call. The download route reads the artifact only and checks its kind and owner.

### Threads (D39)

A person's chats live in `sessions` (the list) and `thread_turns` (what each run showed). All routes need a token and read only the caller's rows; another person's thread id, a missing one and a deleted one are all `404 thread not found`.

| Route | What it does |
|---|---|
| `GET /threads` | the caller's visible threads, newest update first: `{id, title, created_at, updated_at, agent, status}`. `agent` is the agent that did the newest run (an Unknown object before any run); `status` is `new` (no run yet), `running`, `waiting` (a question or an approval is open), `done`, `stopped` or `failed` |
| `POST /threads` | an empty chat, claimed by the caller before its first message (201, title "New chat") |
| `PATCH /threads/{id}` | rename: `{title}`, 1 to 120 characters after whitespace is folded (422 otherwise). A later message never replaces a name |
| `DELETE /threads/{id}` | soft delete: sets `deleted_at`. Runs, steps, artifacts, approvals, sends and `thread_turns` stay, so the audit trail and `GET /runs/{id}/history` still work; `POST /agui` on the id is a 404 |
| `GET /threads/{id}/messages` | `{thread, turns[{run_id, user{id,text}, events[], status}], pending}`. `events` are the stored AG-UI events of the run in the order they were sent (the reply as one TEXT_MESSAGE, CUSTOM cards such as `table.*`, `report.ready`, `document.ready`, `capabilities`, `change.*`, `route.decided`, a typed answer as `USER_MESSAGE`, `RUN_ERROR`); events the run's own records rebuild (`artifact.saved`, `tool.call`, `code.*`, `subagent.*`, `context.compacted`) are not copied, the page reads them from `GET /runs/{id}/history`. `pending` is the open card in the shape RUN_FINISHED sends it, or null |
| `GET /auth/me` | `{id, email}` for the sidebar's user menu |

The title is the first user message with whitespace folded and cut at a word near 60 characters, set once when the first run starts. `AguiService.stream` hands each request to a `TurnRecorder`, which stores the turn row when the run starts and again at each message end, card and error, and at the end of the stream (so a stopped run keeps its text so far). A run answered over several requests (a selection, then gap questions, then an approval) is one turn. `GET /runs/{id}/history` for a run with no steps of its own (a router question or a readiness answer) returns the thread's work, so the inspector keeps the earlier runs; a readiness answer now writes a run row, so its history loads.

## 11. Profiles

| Profile | Model | Sandbox | Use |
|---|---|---|---|
| offline | fake | docker (subprocess fallback) | default, demo, tests |
| replay | replay | docker | recorded Claude run |
| live | Claude | docker | recording; optional demo |
| test | fake with fault injection | subprocess | fast suite |
