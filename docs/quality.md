# Quality over time

The quality story as data: what was measured, when, and what changed. Plain Markdown copy of the Quality tab on the [project page](https://claude.ai/artifact/DBqy6RuLLrDAswbf1DS7TT). The raw reports are in [evals/](evals/). Criterion by criterion proof is in [coverage.md](coverage.md). All numbers are single runs unless noted, and the live numbers vary between runs.

## Tests over time

| Count | Backend tests | Frontend tests |
|---|---|---|
| First count | 779 | 67 |
| Second | 816 | |
| Third | 912 | |
| Fourth | 990 | |
| Fifth | 1,024 | 158 |
| Now (submission) | 1,154 collected, 1,148 pass | 160 |

The 59 files in `backend/tests/asks/` give each brief ask a test under its id. 54 of them re-import and re-run existing tests, so the collected count includes those re-runs. R7, R13, R14, R41 and R56 hold their own tests. See [asks.md](asks.md).

## Routing eval

The router picks the agent or asks one clarifying question. It is scored against labels written by Opus ([evals/routing.md](evals/routing.md)).

| Run | Prompts | Agreement with Opus labels |
|---|---|---|
| Fake model, first rules | 20 | 15 of 20 (75%) |
| Live Haiku | 20 | 20 of 20 (100%) |
| Live Haiku, after a manifest fix | 22 | 22 of 22 (100%) |

Why 22: a live chat test sent the brief's own Patent example ("Which of our inventions should we take to a patent attorney, and why?") to a clarifying question, because the Patent agent's description did not say the notes are already in the workspace. The manifest was fixed, the brief's two examples were added as prompts 21 and 22, Opus relabelled all 22, and the recorded Claude run was re-recorded ([#76](https://github.com/sralli/agent-harness/pull/76)). The fake model's keyword rules were written with the first 20 prompts in view, so its score says the clarify path works and little more.

## Live Claude: code mode against tool mode

The same story (Research, then Patent with selection and approval, then the change files and recheck) on live Claude, one run each. Report: [evals/mode-comparison-live.md](evals/mode-comparison-live.md). Why code mode: [decisions.md](decisions.md) D19, D32, D34.

| Run | Mode | Input tokens | Time | Model calls | Result |
|---|---|---|---|---|---|
| Before caching | Tools | 2.58M, none cached | 1,771 s | not kept | Finished |
| With caching, first run | Tools | not kept | not kept | not kept | Failed at the second handoff |
| Final | Code | 71,958 (37,517 cache reads) | 46 s | 26 | Finished |
| Final | Tools | 3.09M (2.75M cache reads) | 1,263 s | 362 | Finished |

The failure: with strict tool schemas the model could leave out the recipient on the second handoff, and the run failed. Diagnosed and fixed in [#69](https://github.com/sralli/agent-harness/pull/69): strict schemas now require every argument. Caching, trimming and a summary past 500k tokens are D34. Both modes end with the same four documents, byte for byte, and one send ([evals/mode-comparison.md](evals/mode-comparison.md), from `make compare-modes`). Checks both modes passed: the 5 golden competitors, a claim chart row for every golden invention, packet readiness matching the golden answer, 44 of 56 value cells with an excerpt, 5 unknown and 11 unverified values, the poisoned page changing nothing, and one delivery after a restart.

Code mode is built to be cheaper by design, and this run agrees: 14 times fewer model calls, 43 times fewer input tokens, 27 times less time. One run each does not prove the ratio.

These two final rows were measured before the model wrote each step's code (D40), so code mode then made one model call per step. They were not re-run.

## Live Claude: the model writes the code (D40, D41)

| Run | Time | Model calls | Skill steps | First attempt | After feedback | Fell back | Result |
|---|---|---|---|---|---|---|---|
| 4 Dec, first agentic run | not kept | not kept | 13 | 11 | 2 | 0 | Research outputs empty, run still said done (fixed in REF28) |
| 5 Dec, after REF28 | not kept | 48 | 13 | 6 | 7 | 0 | Research outputs real; Patent stopped at selection |
| 5 Dec, after REF29 | 554 s | not kept | not kept | not kept | not kept | not kept | Failed: the model's form code left INV-1's packet a draft (fixed by D41) |
| 5 Dec, after REF31 | 610 s | 55 | 17 | 7 | 9 | 1 | Whole story finished; the replay only matched in the original folder (fixed in REF34) |
| 5 Dec, final ([recording](../recordings/claude_run.json)) | 609 s | 55 | 17 | 7 | 8 | 2 | Whole story finished; sent once; only INV-1's Patent work stale after the change |

## Tool calls per story

| Count | Tool calls |
|---|---|
| First count | 270 |
| Second count | 275 |
| After read-call reuse | 179 |

Read-call reuse answers a repeated read from the run's log. It removed 96 calls. Both modes make the same calls in the same order.

## The answer a person reads

| | Earlier (3 Dec) | Latest (4 Dec) |
|---|---|---|
| Research answer | "The research run recorded 19 findings..." A count and a list. No sellers, no complaint themes, no test | Names the sellers and the price each page states, flags the two NimbleRoom prices as a conflict, gives complaint themes with counts (3 of 19 unique reviews for install effort), says the sample is small, and proposes one test |
| Approval card | Approve and Reject | Names the document, the recipient and the inputs; Edit makes a new request |
| Saved outputs | JSON artifacts and a short overview | 4 Markdown documents, identical in both modes ([examples](examples/)) |
| After the change files | A stale and blocked view | What changed, what is blocked, what is kept, and a Recheck button |

Current screenshots are in [screenshots/](screenshots/README.md) (for example [the research report](screenshots/12-research-report.png), [the approval card](screenshots/05-approval-card.png) and [the change card](screenshots/06-stale-and-blocked-after-change.png)). The early screenshots are on the project page only.

## Links

* [evals/routing.md](evals/routing.md), [evals/mode-comparison.md](evals/mode-comparison.md), [evals/mode-comparison-live.md](evals/mode-comparison-live.md)
* [recordings/README.md](../recordings/README.md): the live Claude run and both walkthroughs
* [coverage.md](coverage.md) and [process/README.md](process/README.md)
