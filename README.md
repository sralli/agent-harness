# Agent harness

One runtime that runs two plug-in agents, Research and Patent, for the Share Ventures assignment ([brief](docs/brief.md)). In code mode (the default) the model writes the code for each step itself, from the skill's instructions and a typed SDK, runs it in a sandbox, and the harness checks the result in code against the step's output contract; failures go back to the model, and after three attempts a tested script runs as a visible fallback. In the final live Claude run, 17 skill steps ran model-written code: 7 passed first time, 8 after feedback, and 2 fell back to the script. Every tool call goes through one tool door that checks permissions, limits and retries.

A send to outside counsel needs a person's approval and happens once. Documents keep versions and lineage, so a change marks exactly what went stale, and a restart loses nothing. It runs offline on a fake model by default, and on live Claude with a key.

**Start here.** People and agents: read this README, then [docs/coverage.md](docs/coverage.md) (every brief criterion with its proof), [docs/decisions.md](docs/decisions.md), [docs/architecture.md](docs/architecture.md) and [docs/process/README.md](docs/process/README.md) (how it was built). [llms.txt](llms.txt) indexes the rest. The project page is https://claude.ai/artifact/DBqy6RuLLrDAswbf1DS7TT (interactive: timeline, decisions flowchart, coverage, quality, 3D system map; the same content is in `docs/` as Markdown).

| Research | Approval | After a change |
|---|---|---|
| ![Research chat with the competitor table](docs/screenshots/02-research-competitor-table.png) | ![Approval card](docs/screenshots/05-approval-card.png) | ![Stale and blocked work after a change](docs/screenshots/06-stale-and-blocked-after-change.png) |

## Quickstart

You need Python 3.12 with [uv](https://docs.astral.sh/uv/), and Node 20 or newer. The full test run and the chat app also need Postgres 16; the scripts start one through Docker if nothing answers on port 5432. No API key is needed except for live Claude.

```
make setup       # install backend and frontend dependencies
make demo        # the whole story in the terminal, offline, a few seconds, no database; "restart" rebuilds the services over the same stores
make test        # all tests (starts Postgres); make test-fast skips the ones that need it
make app         # the chat app: Postgres, API on :8000, web on :3000; Ctrl-C stops both
```

`make check` is the gate a pull request must pass: ruff, pyright, import-linter, the secret scan, frontend lint, types and tests, then pytest.

**Try the chat.** Run `make app` and open http://localhost:3000/sign-up. Sign up with any email and a password of 8 characters or more (there is no seeded user). Then type:

1. `Research who already solves room occupancy sensing`. A competitor table, a short answer with numbered sources and a Competitor landscape document appear.
2. `Which of our inventions should we take to a patent attorney, and why?`. The Patent agent stops at a selection form. Pick INV-1 and INV-4, then answer the two questions about details missing from INV-4's notes ("Unknown" is a fine answer; the forms keep it missing).
3. Approve the send to counsel on the approval card. Open the Outputs tab to read the counsel packets.
4. `apply the change files`. Two new facts arrive (closer prior art, an outside contributor). The chat shows what went stale and what is blocked.
5. Press **Recheck affected work**. INV-1 is rebuilt as version 2, INV-4 is untouched.

Use `APP_API_PORT` and `APP_WEB_PORT` to move the ports.

**Live Claude.** `export ANTHROPIC_API_KEY=...` and `HARNESS_MODEL_MODE=live make app`. Keys are read only from the environment. `make record` runs the demo story on live Claude and saves it for offline replay.

**How a real model connects.** The model sits behind one port with three adapters: the fake rules, a replay of recorded answers, and a Claude adapter. Each decision is a structured request, such as "pick the next action" or "write the code for this skill". Each answer is validated and stored under a call key. Another provider means one new adapter behind that port. Nothing else changes.

All make targets, environment variables and troubleshooting are in [docs/running.md](docs/running.md).

## Architecture

```
 chat (Next.js, AG-UI stream, sidebar, tracker)
        │  POST /agui, server-sent events
        ▼
 FastAPI + login ──► router (cheap model) ──► parent loop (LangGraph, one phase graph per agent)
                                                  │ one action per turn; gates in code
                    ┌─────────────────────────────┼───────────────────────┐
                    ▼                             ▼                       ▼
            skills as code in           ask a person (pause)      read-only checks
            the sandbox (harness_sdk)                             (sub-agents, up to 4)
                    │ every call
                    ▼
            TOOL DOOR: permission, call key, reuse, budget, timeout, retry, log
                    │                               │
          fixture tools, save artifact     request_send ► approval ► send once ► mock firm
                    ▼
            Postgres: runs, steps, artifacts with versions, approvals, send ledger, checkpoints
```

* **Router.** A cheap model picks the agent or asks one clarifying question as a normal reply.
* **Parent loop.** Each agent has fixed phases. The model picks one action per turn, and a gate (a plain function) decides when a phase is done.
* **Skills.** A skill is a folder with `SKILL.md` (instructions and an output contract) and a tested reference script. In code mode the model writes the step's code from the instructions; the reference script is what the offline fake model returns and the fallback after three failed attempts. Code imports only a typed SDK generated from the tool catalog.
* **Tool door.** Every call is checked against the agent's tool list, given a stable call key, reused if already made in the run, and bounded by budget, timeout and retries (only for safe reads).
* **Approvals and send once.** A send only creates an approval bound to an exact fingerprint of the action. The ledger writes the intent before the send, so a repeat never delivers twice.
* **Artifacts and lineage.** Outputs are saved as `id@version` with the versions they were built from. Nothing is overwritten.
* **Change tracker and recheck.** A new or changed fixture marks only its dependents stale, cancels approvals on affected packets and blocks work that needs a person. Only a person starts the recheck.
* **Restart.** Postgres holds the LangGraph checkpoints and every record. On boot, a send left half done is settled by asking the firm by key, and open questions and cards are read back.
* **Chat.** An AG-UI event stream with live tracker, stop button, per-person chats in a sidebar and full history on reload.

**Why code mode.** The Microsoft Research Asia paper ["Freehand: The Bitter Lesson Comes to Agent Harnesses"](https://arxiv.org/abs/2612.02442) (arXiv:2612.02442, 1 Dec 2026) reports that a minimal harness, giving the model a shell, memory and a cost meter, beat each model's own harness in all 11 settings, by 5.1 points at 49% lower cost. Lower-tier models still did better with more scaffolding.

Here the model or a skill writes code against one SDK, an idea also found in the Microsoft Agent Framework [CodeAct docs](https://learn.microsoft.com/en-us/agent-framework/agents/code_act). On live Claude, measured before the model wrote the step code (D40), the same story took 26 model calls in code mode and 362 in tool mode, with the same outcomes ([report](docs/evals/mode-comparison-live.md)). With D40 the offline count in code mode is 39: the 26 plus one write_code call per skill step (13 on the fake model, which answers each with the skill's script); [docs/evals/mode-comparison.md](docs/evals/mode-comparison.md) has the current table.

The boundaries stay in the host. Every SDK call goes through the tool door (permissions, budgets, approvals, send once), so freedom in the code never widens what an agent may do. In code mode the model writes the code for each skill step, runs it in the sandbox and checks the result against the step's output contract; after three failed attempts the skill's tested script runs and the step is marked as a fallback (D40). The four steps that fill and send the counsel forms always run their tested scripts, because a live run showed the model's form code leaving answerable fields empty (D41). `HARNESS_CODE_WRITER=script` runs the scripts directly. Tool mode is kept behind a toggle (D32) for comparison.

Layers are enforced by import-linter: domain, then ports, then core and adapters, then api. Detail: [docs/architecture.md](docs/architecture.md). Reasons for each choice: [docs/decisions.md](docs/decisions.md) (D1 to D41; build-process decisions are in [docs/process/build-decisions.md](docs/process/build-decisions.md)).

## Workflows

Each agent is a list of phases. A phase has skills, a gate, and sometimes a point where a person must answer. A gate checks that the required outputs exist and are current. Content checks run after every step against the skill's output contract (declared in its SKILL.md): fields, grounding to real sources or an Unknown with a reason, and no legal-opinion wording. A gate that fails because evidence is missing ends the run as partial or blocked and says why. Telling the model to "mark it ready" never changes a gate.

**Research**

| Phase | What it does | Gate (required outputs exist) | Person asked | Output |
|---|---|---|---|---|
| scope | States segment, geography and boundary | All three are saved | Asks the missing one, one question at a time | research scope |
| discover | Finds and resolves competitors | the leads and company list are saved and current; the contract requires at least one company | none | company list |
| check | Fetches each company page | Each fetched or marked unverified | none | page checks |
| voice | Reads customer reviews | Findings carry source, date, geography | none | voice of customer |
| synthesize | Types findings, builds the matrix | Every cell has an excerpt or is Unknown | none | matrix, run report |
| publish | Proposes one experiment | Versioned outputs, thresholds marked as proposals | none | experiment, landscape document |

**Patent**

| Phase | What it does | Gate | Person asked | Output |
|---|---|---|---|---|
| intake | Reads the four candidate inventions | Missing detail is listed, never invented | Asked per invention at selection | invention records |
| prior_art | Searches publications | Independent claims found, families grouped | none | prior-art families |
| compare | Compares features | Each cell disclosed, not found or unclear, with excerpt | none | feature matrix |
| recommend | One action per invention | Recommendation cites its evidence | none | recommendations, review memo |
| select | Waits for a choice | Selection saved as a record | Person picks inventions | selection |
| prepare | Fills forms, checks fields | Each field complete, missing or needs counsel | none | forms, validation |
| packet | Builds the counsel packet | Readiness computed in code | none | counsel packet |
| handoff | Requests the send | Approval pending or decided | Person approves or rejects | send request |

**Change and recovery**

1. A person says `apply the change files`. The new facts join the fixtures as a new collection version.
2. The tracker marks dependent artifacts stale, cancels pending approvals on the old packet and blocks steps that need a person. Unaffected work (INV-4) stays current.
3. The chat shows what is stale, blocked and kept, and the open question for counsel.
4. A person presses Recheck. Only the stale work reruns, through the same skills.
5. The packet becomes version 2. A late request to send version 1 is refused. No new send is requested until counsel answers the open question.

**Why this design.** In code mode the model writes one short program per step instead of one model call per tool call, so a step costs one or two model calls. Every call it makes still passes the tool door, and every answer is recorded under a call key, so a replay or a restart repeats nothing. Content is checked in code against each skill's contract, and gates live in code, because a model cannot be trusted to judge its own completion. Approvals sit at the tool door because that is the only place a side effect can happen, so no skill can skip them. Per-agent phase graphs make the states, dependencies and checks readable in one file ([decision rules](docs/decision-rules.md), [tool schemas](docs/tool-schemas.md)).

## How to add an agent

```
python scripts/new_agent.py my-agent
```

This writes `backend/agents/my-agent/{agent.yaml,SKILL.md,phases.py}` and one starter skill. Then edit the manifest, `agent.yaml`:

* `description`, `can` and `examples`: shown on the welcome card and used by the router.
* `tools`: names from the tool catalog. The door denies and logs any tool not listed.
* `skills` and `phases`: each phase names its gate function in `phases.py` and the skills the model may pick.
* `limits`: CPU, memory, wall time and SDK calls for the sandbox.

Add skills as folders under `backend/skills/`. Skill scripts import `harness_sdk` and the standard library only. The registry loads the folder at boot and the router offers the agent. No harness code is edited. [`test_plugin_agent_in_the_app.py`](backend/tests/e2e/test_plugin_agent_in_the_app.py) drops in an agent and checks that it runs with its own tools and is denied the rest.

## What you get

Every run ends in readable documents, built from stored records only. A missing value reads "Unknown". Documents carry no legal view.

* **Competitor landscape** (Research): [example](docs/examples/competitor-landscape.md).
* **Invention review memo**, one section per invention (Patent): [example](docs/examples/invention-review-memo.md).
* **Counsel packet** per selected invention, with forms and open questions: [example](docs/examples/counsel-packet-INV-1.md).
* **Run report** under each answer: findings by kind (fact, vendor claim, inference, unknown, conflict), caveats and numbered sources. A hover shows the excerpt behind a claim.
* **Downloads.** Each document is a Markdown file, served by the API and also written under `backend/var/outputs/<user id>/<document id>/`.

Fixtures are fictional and labelled SYNTHETIC: [backend/fixtures](backend/fixtures), with templates, golden outputs and example conversations. `make examples` regenerates the documents above.

## Evidence

* **Tests.** 1,148 backend tests pass (1,154 collected, 4 skipped, 2 expected failures) and 160 frontend tests pass. They cover unit, workflow and end-to-end flows, an injected web page that changes nothing, and a plug-in agent. The 59 ask files in `backend/tests/asks/` re-run some unit tests under the brief's ask ids (54 of them re-import existing tests), so the count includes those re-runs. Tests run offline on the fake model. [docs/asks.md](docs/asks.md) maps every ask to its tests, and `make coverage` (needs Postgres, started as for `make test`) prints pass or fail per ask. [docs/coverage.md](docs/coverage.md) lists every brief criterion with how it was checked: tests only, or also in the running app.
* **Routing eval.** 22 prompts scored against Opus labels: 22/22 on live Haiku 5.5, 22/22 replayed offline. [docs/evals/routing.md](docs/evals/routing.md).
* **Code mode against tool mode, live Claude.** The same story, one run each, recorded before the model wrote step code ([report](docs/evals/mode-comparison-live.md)). Code mode took 46 seconds and 26 model calls, with about 72,000 input tokens. Tool mode took 1,263 seconds and 362 calls, with about 3.09 million input tokens (2.75 million from cache). Both reached the same result.
  These counts predate the read-call reuse, which answers a repeated read from the run's log, so a fresh run would show fewer tool calls. The fake-model comparison is in [docs/evals/mode-comparison.md](docs/evals/mode-comparison.md): 179 tool calls in both modes, 26 against 378 model calls, no differences in saved outputs.
* **Recorded live run.** [recordings/claude_run.json](recordings/claude_run.json) holds the 55 real Claude answers of the final run (5 Dec), and a test replays them offline ([how it was made](docs/recording.md)). The whole story finished in 609 seconds. The model wrote the code for 17 skill steps (the 13 of the first pass, 2 rerun after the selection and 2 rerun by the recheck): 7 passed on the first attempt, 8 after contract feedback, and 2 fell back to the tested script. INV-1's packet was rejected once, then approved and sent once. After the change, only INV-1's Patent work went stale; the Research outputs and INV-4's forms were kept.
* **Watch it.** The whole story is recorded twice, each in two parts with the API process restarted between them: offline on the fake model ([part 1](recordings/walkthrough/1-before-restart.webm), [part 2](recordings/walkthrough/2-after-restart.webm); `make walkthrough`) and on live Claude ([part 1](recordings/walkthrough-live/1-before-restart.webm), [part 2](recordings/walkthrough-live/2-after-restart.webm); `make walkthrough-live`). The offline videos are from the final code. The live videos are from 4 Dec, before the model wrote each step's code; a live re-record on the final code stopped at the app's per-run tool call limit while the model retried its code, and the final live run is in the recording above instead. [Screenshots](docs/screenshots/README.md) cover every screen, and `make demo` output is explained in [docs/demo.md](docs/demo.md).
* **Quality over time.** Tests, routing eval, live runs and tool calls per story: [docs/quality.md](docs/quality.md).

## How this was built

I wrote the brief into 59 testable asks and contracts before any code. Then I directed Claude Code agents package by package: Sonnet builders, and Opus reviewers and auditors. Independent audits checked each ask in the running app, and live browser tests found bugs the unit tests missed (for example [#60](https://github.com/sralli/agent-harness/pull/60), [#61](https://github.com/sralli/agent-harness/pull/61), [#76](https://github.com/sralli/agent-harness/pull/76)). I made the calls on scope, safety and design. The story, the decisions I made and the timeline are in [docs/process/README.md](docs/process/README.md). The build record (team prompts, package specs, reviews) is under [docs/process/](docs/process/).

## Known limitations

* **The sandbox is not a security boundary** (D31, D40, issue #34). Model-written code runs in the subprocess sandbox with an empty environment and a static check that can be bypassed (a review showed a probe reaching a local socket and files). It is not a security boundary. Executing model code in a Docker sandbox is out of scope for this submission and is the first production step. A Docker sandbox exists and passes its contract tests where Docker runs.
* **Docker is out of scope for this submission.** The build Mac was short on disk (often under 2 GB free), so only Postgres runs in Docker (one small container). The demo, the app, the screenshots and both recordings run skills through the subprocess fallback; the Docker sandbox is exercised only by its contract tests. Making the Docker sandbox the default, hardening it and running its suite in CI is marked as the first improvement (below).
* **One process.** Boot recovery takes a Postgres lock, so a second process skips it. Several replicas are not supported.
* **Shared fixtures.** The venture's facts are one working copy. When one user applies the change files, every user's dependent outputs go stale. This is on purpose, since the change is a fact about the venture.
* **Basic sign-in.** The token is kept in `localStorage`, and login attempts have no rate limit.
* **Old chats.** Chats made before the threads change have no stored messages. They read "New chat" until renamed, and their runs show only in the inspector.
* **The legal check is pattern based.** It flags phrases about patentability, freedom to operate, claim drafting and deadlines. It can miss a new wording.
* **No fresh approval in the change demo.** The recheck moves INV-1 to "more evidence first", and counsel's answer on the outside contributor (P-5) is not recorded in the app. So the packet is rebuilt as version 2 and no send is requested; the old approval stays void. The app has no way yet to record counsel's answer, which is the step that would let INV-1 go back to counsel review with a fresh approval.
* **Lineage is per artifact.** The claim chart, recommendation and competitor matrix are each one artifact for all inventions, so a change reruns the whole artifact.
* **Tool mode costs more.** About 43 times the input tokens and 27 times the time of code mode in the live comparison, even with prompt caching.
* **The fake model checks the harness only.** It follows rules over the facts it is given and shows no judgement. One live run is recorded.
* **Mock counsel and fixture web.** No real firm, patent office or website is contacted.

## What I would build next

* Close issue #34 (out of scope here because of disk space on the build machine): make Docker the only sandbox, harden it, and run its tests in CI.
* Record counsel's answer in the app, so a recheck can reopen the send for INV-1.
* Let agents start a recheck themselves, after a person has reviewed the change.
* Save the claim chart, recommendation and matrix per invention, so a change reruns only its own entries.
* Replace fixture search with a live adapter behind the same tool schemas, and add a real counsel hand-off adapter.
* Add login rate limits and move the token to an http-only cookie.
* Grow the routing eval beyond 22 prompts, and run the code and tool mode comparison on more stories.

Status of the repo: [STATUS.md](STATUS.md). Instructions the coding agents ran on: [AGENTS.md](AGENTS.md).
