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
