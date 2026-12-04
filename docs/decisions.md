# Decisions

Why the system is shaped the way it is. The interactive version, with a decision matrix, is the owner's system map. Do not reopen these in code; raise a PR labelled `needs-owner` instead.

| ID | Date | Decision | Chosen | Why |
|---|---|---|---|---|
| D1 | 1 Dec | Language | Python 3.12 | Team experience; richest agent tooling |
| D2 | 1 Dec | Interface | Minimal web chat | Easy to follow in a walkthrough |
| D3 | 1 Dec | Runtime | LangGraph 1.2 | Production experience with interrupts and Postgres checkpoints; the harness owns plug-ins, permissions, approvals, send-once, versions, staleness |
| D4 | 1 Dec | Plug-ins | Agents, tools and model switch swappable; the loop stays LangGraph's | Proves pluggability without rebuilding the loop |
| D5 | 1 Dec | UI protocol | AG-UI | Maintained LangGraph Python adapter with pause and resume |
| D6 | 2 Dec | Loop shape | Fixed phases with gates, free parent loop inside | Brief wants explicit states and checks |
| D7 | 2 Dec | Sub-agents | Read-only, up to 4, one level, via LangGraph Send; first to cut | Parallel checks with one writer |
| D8 | 2 Dec | Code mode | Not at runtime | Replaced by D19 |
| D9 | 2 Dec | Storage | SQLite | Replaced by D12 |
| D10 | 2 Dec | Approval design | Server-held, bound to an action fingerprint | Blocks edits and replays without signatures |
| D11 | 3 Dec | Builder | Claude Code | Brief encourages AI coding tools |
| D12 | 3 Dec | Storage | Postgres in Docker, no vector database | Parallel writes; data too small for vectors |
| D13 | 3 Dec | AI gateway | None | Extra server and supply-chain risk for no marks |
| D14 | 3 Dec | Login | FastAPI Users with open sign-up | Verified identity makes separation testable; offline |
| D15 | 3 Dec | Offline model | Fake model plus replay | Brief names a fake-model mode twice; replay alone fails on changed inputs |
| D16 | 3 Dec | Recorded Claude run | Required | Shows a real model drives the same harness |
| D17 | 3 Dec | Routing | Cheap model plus an eval against Opus labels (about 20 prompts) | Routing quality is measured |
| D18 | 3 Dec | Generative UI | Vercel AI Elements fed by AG-UI events | One protocol, good components |
| D19 | 3 Dec | Code mode | Default path: Python SDK in a locked Docker sandbox; sends only as requests | Direction of agent tooling; guarantees kept by the tool door |
| D20 | 3 Dec | Skills | Agent Skills folders with tested scripts drive the work | Fixed tested code runs; the model writes glue |
| D21 | 3 Dec | Progress tracking | StepRecord every turn plus a live tracker | Brief: track steps, blockers, versions, next action; inspectable runs |
| D22 | 3 Dec | Crash mid-step | Reuse the recorded model answer; stable keys on every SDK call | Prevents a rerun writing different code |
| D23 | 3 Dec | Demo content | mmWave radar, offices US and UK, fictional competitors, SYN- ids; self-calibration and battery-saving sampling | Believable; one candidate changes, one stays untouched |
| D24 | 3 Dec | Build team | Cloud sessions: 12 builders, 6 spec reviewers, 1 code reviewer, 1 integrator; spine first | Parallel work on a shared contract |
| D25 | 3 Dec | Merging | Reviewers merge when checks pass; if anything breaks, hold and ask the owner | Fast normally, a person decides when it breaks |
| D26 | 3 Dec | Code standards | SOLID, typed Python, ports and adapters, import-linter | Mechanically checkable |
| D27 | 3 Dec | Review verdicts and merge lock | Verdict comments plus a comment lock on issue #1 | One shared GitHub account cannot approve its own PRs or tell sessions apart |
| D28 | 3 Dec | Docker tests for the sandbox | WP05 merges only after the owner posts a Docker test run | Cloud sessions have no Docker daemon |
| D29 | 3 Dec | asks.yaml merge conflicts | Keep both sides when packages only add entries; verdicts carry over; other shared-file conflicts hold | Append-only conflicts are routine; make check still guards the merge |
| D30 | 3 Dec | Agent count after the usage limit | Run only sessions with live work; no review subagents | 17 sessions plus subagents hit the 5-hour limit and stopped everything |
| D31 | 3 Dec | Code sandbox security | Defer hardening: WP05 merges on its functional acceptance tests; static-check bypasses and the Docker run are tracked in #34 | Ship the working harness first; a text check cannot be made airtight, Docker becomes the boundary later |
| D32 | 3 Dec | Execution mode toggle | Code mode stays the default; HARNESS_EXECUTION_MODE=tools runs the same agents with regular tool calls through the same door; make compare-modes reports both | Owner wants to measure regular tool calling against code mode on the same fixtures |
| D33 | 4 Dec | Who starts a recheck | Only a person: the `/recheck` chat command (the UI sends it from a "Recheck affected work" button). `/changes` stops at mark and block, and no agent or change command starts a recheck automatically | The owner wants the person to see what a change touched before work is rerun; agent-driven recheck comes later |
| D33a | 4 Dec | Send after a recheck (addendum to D33) | A rebuilt packet gets a fresh send approval only when the new advice for that invention is counsel review and no open counsel question names it. Otherwise the recheck result says "No send requested for INV-x: ..." | A recheck that moves an invention to "more evidence first" must not ask the person to send it to counsel in the same breath |
| D34 | 4 Dec | Context in tool mode | Prompt caching in the Claude adapter (breakpoints on the system text, the stable facts and the moving tail; tool mode sent as an append-only conversation); trim old tool results in one batch past 40k estimated tokens, keeping the last 6; trim at any size when a step resumes after 300 s idle; fold older history into one model-written summary past 500k. Thresholds are env settings (`HARNESS_TRIM_TOKENS` and four more, see README) | Tool mode resent the whole history every turn (2.58M input tokens against 72k for code mode); caching makes the resend cheap, trimming and the summary keep the window bounded. Each trim is a cache miss, so it runs in rare large batches. A cold cache (idle past the 5 minute lifetime) is a miss anyway, so compacting then costs nothing extra |
| D35 | 4 Dec | How the router asks when a request is unclear | As a normal assistant reply that ends the turn, the way chat harnesses do: no paused run, no question card, the message box stays open. Each new message carries the last six turns of the conversation (AG-UI `messages`), and the router sees them as `conversation`, so a short reply like "go ahead" routes in context. Pauses (interrupts) stay for answers that must be saved or that gate a side effect: the candidate selection, send approvals, missing invention details and the research scope | A greeting does not need a saved question or a locked composer; a pause there showed a fake "Route" step and an answer form. The conversation is client data used for routing only; it grants nothing |
| D36 | 4 Dec | How a run report is made | The report is built from the run's stored records (typed findings with excerpts, page checks, review themes, recommendations with their cites, prior-art status records, gap questions); one follow-up model call (`Purpose.REPORT`) is given those findings as facts and writes only the overview and the follow-up questions. Its answer is checked: any finding id (F1...) or source id it mentions must exist in the facts, a Patent text may not give a view on patentability, and an item that fails is dropped. If the call fails or nothing usable comes back, rule-based text is used, so a report never blocks or fails a run. The report is saved as a `run-report` artifact made from the run's outputs, and a later change does not mark it stale (it records what the run found when it ran) | A card of model prose would break "each recommendation must trace to its evidence"; findings and snippets therefore come only from records, and the model only words and suggests. One call keeps the cost and the replay surface small. Reports exist on the chat path only: the loop, `make demo` and the recorded Claude run are unchanged |
