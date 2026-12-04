# How this was built

I built this in two days (3 to 4 December 2026, times in UTC) by directing Claude Code agents. I wrote the plan and made the calls. The agents wrote the code and reviewed each other. Everything about the build is kept here, in the open, so you can see how each choice was made. The system itself is described in the [README](../../README.md) and [docs/architecture.md](../architecture.md). The interactive version of all this is the [project page](https://claude.ai/artifact/DBqy6RuLLrDAswbf1DS7TT).

## What I did

1. **Brief first.** I turned the brief into 59 testable asks and wrote the contracts before any code: architecture, tool schemas and 26 work package specs in four waves ([asks](../asks.md), [architecture](../architecture.md), [packages](packages/)).
2. **Directed agents package by package.** Sonnet builders each took one package. Opus reviewers checked each pull request against its package file and the brief, and one Opus code reviewer checked layers, typing and secrets ([team](team/process.md), [prompts](team/prompts/)).
3. **Independent audits.** Opus auditors checked each ask in the running app as well as in tests. The coverage audit ([#64](https://github.com/sralli/agent-harness/pull/64)) found 9 asks that passed their tests and failed in the app. The final verification ([#80](https://github.com/sralli/agent-harness/pull/80)) found 16 more issues (1 critical, 3 high, 7 medium, 5 low). All were fixed.
4. **Live browser tests.** Driving the real app on live Claude caught bugs the unit tests missed:
   * Thread ownership was lost after a restart ([#60](https://github.com/sralli/agent-harness/pull/60)).
   * The counsel question was lost for every user but the first ([#61](https://github.com/sralli/agent-harness/pull/61)).
   * The brief's own Patent example was routed to a clarifying question ([#76](https://github.com/sralli/agent-harness/pull/76)).
   * Live Patent selection got stuck ([#77](https://github.com/sralli/agent-harness/pull/77)), and a clarify left a history that returned 404 ([#78](https://github.com/sralli/agent-harness/pull/78)).
5. **I made the calls.** The product and runtime decisions are in [decisions.md](../decisions.md), the build rules in [build-decisions.md](build-decisions.md).

## Calls I made

| ID | Call | Why |
|---|---|---|
| [D29](build-decisions.md) | Keep both sides of append-only merge conflicts in `asks.yaml` | These conflicts are routine, and `make check` still guards the merge |
| [D30](build-decisions.md) | After the usage limit, run only sessions with live work | 17 sessions plus subagents hit the 5 hour limit and stopped everything |
| [D31](../decisions.md) | Defer sandbox hardening; Docker is the later boundary (issue 34) | Ship the working harness first; a text check cannot be airtight |
| [D32](../decisions.md) | Tool mode behind a toggle, code mode the default | I wanted to measure regular tool calls against code mode on the same fixtures |
| [D33](../decisions.md) | Only a person starts a recheck | A person should see what a change touched before work reruns |
| [D35](../decisions.md) | The router asks as a normal chat reply | A greeting needs no saved question or locked composer |
| [D36](../decisions.md) | Run reports built from stored records; the model only words them | Every statement has to trace to evidence |
| [D37](../decisions.md) | Stream while the run works, with a Stop button | The chat sat dead and then dumped everything at once |
| [D38](../decisions.md) | Usable documents in both modes | A run should end in something a person can read and send, where it used to end in JSON |
| [D39](../decisions.md) | Chat threads per person, with history on reload | One place to see each person's chats, apart from everyone else's |
| [D40](../decisions.md) | The model writes and checks its own code | Fixed scripts make the model a router; code mode should let it write the glue, checked in code with a visible fallback |
| [D41](../decisions.md) | The counsel steps run the tested script | A live run showed the model's form code leaving fields empty that the sources answer; forms going to counsel are filled by reviewed code |

## Timeline (UTC)

Merged pull requests are on [GitHub](https://github.com/sralli/agent-harness/pulls?q=is%3Apr+is%3Amerged).

| Time | What happened |
|---|---|
| 1 Dec | Planning chat: language, interface, runtime, plug-ins, UI protocol (D1 to D5) |
| 2 Dec | Loop shape, sub-agents, code mode, storage, approval design (D6 to D10) |
| 3 Dec 05:00 | Brief copied as the source of truth; 59 asks mapped to required tests |
| 3 Dec 07:00 to 09:00 | Build plan decided (D11 to D28); contracts written: architecture, tool schemas, 26 package specs |
| 3 Dec 11:07 | Spine merged ([#2](https://github.com/sralli/agent-harness/pull/2)); wave 1 packages follow, chat UI at 12:31 ([#12](https://github.com/sralli/agent-harness/pull/12)) |
| 3 Dec 12:19 | D29: merges resume |
| 3 Dec 13:00 | Spec and code reviews on every package (13 reviewer sessions on 3 Dec) |
| 3 Dec 18:23 | Code sandbox merged on its functional tests, hardening deferred (D31, [#8](https://github.com/sralli/agent-harness/pull/8)) |
| 3 Dec 18:57 | Parent loop and phases merged ([#35](https://github.com/sralli/agent-harness/pull/35)) |
| 3 Dec 20:41 | Demo, README and first recording ([#42](https://github.com/sralli/agent-harness/pull/42)) |
| 3 Dec 21:03 | First live Claude recording of the story ([#43](https://github.com/sralli/agent-harness/pull/43)) |
| 3 Dec 21:37 | REF1: chat endpoint wired end to end ([#46](https://github.com/sralli/agent-harness/pull/46)) |
| 4 Dec 00:37 | Live tool mode finishes the story, with the live comparison ([#54](https://github.com/sralli/agent-harness/pull/54)) |
| 4 Dec 05:52 | Routing eval against Opus labels, live Haiku run ([#56](https://github.com/sralli/agent-harness/pull/56)) |
| 4 Dec 06:45 | D33: recheck only by a person ([#57](https://github.com/sralli/agent-harness/pull/57)) |
| 4 Dec 07:22 | Browser test found thread ownership lost on restart; fixed ([#60](https://github.com/sralli/agent-harness/pull/60)) |
| 4 Dec 08:44 | Opus coverage audit; 9 asks pass tests but fail in the app; all fixed ([#64](https://github.com/sralli/agent-harness/pull/64)) |
| 4 Dec 08:44 | Prompt caching, trimming and compaction ([#62](https://github.com/sralli/agent-harness/pull/62)) |
| 4 Dec 09:26 | D36 run reports ([#68](https://github.com/sralli/agent-harness/pull/68)) |
| 4 Dec 10:09 | Final live code against tool comparison ([#72](https://github.com/sralli/agent-harness/pull/72)) |
| 4 Dec 10:32 | D37 live streaming chat and design ([#71](https://github.com/sralli/agent-harness/pull/71)) |
| 4 Dec 11:35 | D38 usable documents in both modes ([#74](https://github.com/sralli/agent-harness/pull/74)) |
| 4 Dec 11:51 | The brief's Patent example routes to Patent; live runs re-recorded ([#76](https://github.com/sralli/agent-harness/pull/76)) |
| 4 Dec 12:20 | D39 sidebar and threads ([#78](https://github.com/sralli/agent-harness/pull/78)) |
| 4 Dec 17:26 | Opus final verification: 16 issues, all fixed ([#80](https://github.com/sralli/agent-harness/pull/80), [#81](https://github.com/sralli/agent-harness/pull/81)) |
| 4 Dec | README cut short, detail moved to docs ([#82](https://github.com/sralli/agent-harness/pull/82)); walkthrough on live Claude ([#83](https://github.com/sralli/agent-harness/pull/83)) |

## The build record

* [build-decisions.md](build-decisions.md): team shape, merge rules, how I handled the usage limit (D11, D24 to D30).
* [packages/](packages/): the 26 work package specs, WP00 to WP25.
* [team/process.md](team/process.md) and [team/prompts/](team/prompts/): roles, waves, and the prompts the builder, reviewers and integrator ran on. The root [AGENTS.md](../../AGENTS.md) and [CLAUDE.md](../../CLAUDE.md) are the instructions the coding agents read.
* [reviews/](reviews/): review output kept from the build.
* [plans/](plans/): the plan for the tool mode toggle.
* The result: [coverage.md](../coverage.md), [quality.md](../quality.md), [decisions.md](../decisions.md).
