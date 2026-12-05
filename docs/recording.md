# Recording the live Claude run (owner, local machine)

The recording shows a real model driving the same harness (D16). The key stays in your shell: it is read from `ANTHROPIC_API_KEY` in the process environment only, never from a file, and never written to disk.

```
export ANTHROPIC_API_KEY=...        # your own key, in this shell only
make record                         # writes recordings/claude_run.json
git add recordings/claude_run.json  # after you have looked at it
```

What `make record` does: it runs the same story as `make demo` with `ClaudeModel` (Sonnet 5.5 `claude-sonnet-5-5` for decisions, Haiku 5.5 `claude-haiku-5-5` for routing and cheap checks) behind the usual model switch. Each answer is written through the recording guard, which refuses anything that looks like a key. The finished file is checked again, and for the exact key value, before it is kept. If a check fails nothing is written. With no key set the command prints a message and exits 2.

The file has `mode`, `models`, `completed`, the printed `story` lines and `calls` (answers by call key, with input hashes, never the raw inputs). `harness.adapters.models.ReplayModel` replays it offline: `demo.load_recording(path, dir)` unpacks it into a replay store. The replay test (`backend/tests/e2e/test_replay_of_the_recorded_claude_run.py`) runs the whole story through `ReplayModel` with no network and checks its outcomes: Research done, Patent stopped at selection, sent once, INV-1's packet rebuilt as v2, and who wrote each step's code.

Costs and safety:
* About one model call per loop turn (a few dozen), mostly Sonnet. Read the printed story before committing the file.
* The model only chooses the next skill; the skills are the repo's own tested scripts. The subprocess sandbox that runs them is not a security boundary (D31, #34), so do not point this at untrusted code.
* The live model may choose differently from the fake one; the approval, change and recovery steps of the story are scripted and behave the same.

## Why the live recording shows Patent `paused` with 0 saved artifacts

`recordings/claude_run.json` prints `[patent] routed to 'patent': paused; 0 saved artifacts`, while the fake run prints 8 saved artifacts. The recorded phases show the live run did the work: `intake`, `prior_art`, `compare` and `recommend` are `done` and `select` is `waiting`. Two causes:

1. **A harness bug in what a paused run reports.** `ParentLoop` built the paused result from the root graph state, which does not hold the agent subgraph's `refs`, so a paused run always reported 0 saved artifacts although its artifacts were saved and its step records list them. Fixed: a paused result now reads its refs back from the step records (`ParentLoop._saved_refs`, covered by `test_door_approvals.py`). A new recording will show the real count.
2. **A model difference, not a bug.** At `select` the fake model finishes the phase, the gate blocks it (no selection) and the run ends `blocked`. The live model asked the user which inventions to prepare, so the run paused with a question. Both are the intended stop: only a person may choose the candidates.

Two smaller changes in the same area: each live turn now carries the agent's `SKILL.md` instructions, the phase and explicit action rules (`TurnRunner`; before, only the facts and "Pick exactly one action" were sent), and the demo prints the phase a run actually stopped at instead of a fixed "stops at 'select'" line.

The existing recording predates these changes. The owner should run `make record` again; this session cannot (no key).
