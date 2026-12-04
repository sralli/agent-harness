# Routing eval

`make eval-routing` routes 20 prompts (`backend/evals/routing/prompts.json`) and scores the router against labels written by Opus 5.5 (`backend/evals/routing/labels.json`, made with `python -m evals.routing.label`). The prompts cover the Research agent (8), the Patent agent (7) and unclear requests that must get a clarifying question (5).

Run on 4 Dec 2026:

| Router model | Agreement with Opus labels | Misses |
| --- | --- | --- |
| Haiku 5.5, live (`--mode live --record`) | 20/20 = 100% | none |
| Haiku 5.5, replayed from `backend/evals/routing/recordings/` (`--mode replay`, offline) | 20/20 = 100% | none |
| Fake model (`--mode fake`, the default; the app's own fake rules) | 20/20 = 100% | none |

Opus agreed with the hand-written labels the file held before on all 20 prompts.

The fake model is a rule set for offline runs. It routes on keywords: patent words go to Patent, market and competitor words to Research, and a message with neither gets one clarifying question (it used to send every such message to Research, so "hello" started a full Research run). The clarify path through the app is tested in `backend/tests/e2e/test_questions_in_the_app.py` (R04). The keyword list was written with these 20 prompts in view, so the 20/20 shows the clarify path works and says little about prompts nobody has seen. Replay mode gives the real router's answers offline, without a key.
