# Routing eval

`make eval-routing` routes 20 prompts (`backend/evals/routing/prompts.json`) and scores the router against labels written by Opus 5.5 (`backend/evals/routing/labels.json`, made with `python -m evals.routing.label`). The prompts cover the Research agent (8), the Patent agent (7) and unclear requests that must get a clarifying question (5).

Run on 4 Dec 2026:

| Router model | Agreement with Opus labels | Misses |
| --- | --- | --- |
| Haiku 5.5, live (`--mode live --record`) | 20/20 = 100% | none |
| Haiku 5.5, replayed from `backend/evals/routing/recordings/` (`--mode replay`, offline) | 20/20 = 100% | none |
| Fake model (`--mode fake`, the default) | 15/20 = 75% | the five unclear prompts go to Research |

Opus agreed with the hand-written labels the file held before on all 20 prompts.

The fake model is a rule set for offline runs; in this eval it sent all five unclear prompts to Research instead of asking. The clarify path itself is tested in code (R04) with a model answer that asks. Replay mode gives the real router's answers offline, without a key.
