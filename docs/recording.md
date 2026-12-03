# Recording the live Claude run (owner, local machine)

The recording shows a real model driving the same harness (D16). The key stays in your shell: it is read from `ANTHROPIC_API_KEY` in the process environment only, never from a file, and never written to disk.

```
export ANTHROPIC_API_KEY=...        # your own key, in this shell only
make record                         # writes recordings/claude_run.json
git add recordings/claude_run.json  # after you have looked at it
```

What `make record` does: it runs the same story as `make demo` with `ClaudeModel` (Sonnet 5.5 `claude-sonnet-5-5` for decisions, Haiku 5.5 `claude-haiku-5-5` for routing and cheap checks) behind the usual model switch. Each answer is written through the recording guard, which refuses anything that looks like a key. The finished file is checked again, and for the exact key value, before it is kept. If a check fails nothing is written. With no key set the command prints a message and exits 2.

The file has `mode`, `models`, `completed`, the printed `story` lines and `calls` (answers by call key, with input hashes, never the raw inputs). `harness.adapters.models.ReplayModel` replays it offline: `demo.load_recording(path, dir)` unpacks it into a replay store. The replay test in `backend/tests/e2e/test_replay_of_the_recorded_claude_run.py` skips until the file exists and then checks it is present and non-empty.

Costs and safety:
* About one model call per loop turn (a few dozen), mostly Sonnet. Read the printed story before committing the file.
* The model only chooses the next skill; the skills are the repo's own tested scripts. The subprocess sandbox that runs them is not a security boundary (D31, #34), so do not point this at untrusted code.
* The live model may choose differently from the fake one; the approval, change and recovery steps of the story are scripted and behave the same.

## Why the first live run showed Patent paused with 0 saved artifacts (REF2 finding)

The first recording had the Patent agent `paused` with 0 saved artifacts, while the fake run saves 8 before it stops at `select`. That was a harness bug, in two parts:

1. **The live model was given no agent instructions.** Each turn sent Claude only `phase`, `skills`, `done_skills` and the one line "Pick exactly one action for this turn." The agent's `SKILL.md` (what the phases are, "run invention-intake, then gap-questions") never reached the model, and nothing said when `ask_user` is allowed. With no context, the live model could answer `ask_user` on turn one. The loop pauses on that question, so the run was `paused` before any skill had run. The fake model follows fixed rules and never does this. Fix: `TurnRunner` now sends the agent's instructions, the current phase and explicit action rules (`core/loop/turns.py`).
2. **The demo printed a fixed line** ("The Patent agent stops at 'select'") whatever the run did, so the story read as if the live run had reached `select`. It now prints the phase the run actually stopped at, taken from its step records.

The earlier recording is no longer representative. The owner should run `make record` again; this session cannot (no key).
