# Routing eval

`make eval-routing` routes 22 prompts (`backend/evals/routing/prompts.json`) and scores the router against labels written by Opus 5.5 (`backend/evals/routing/labels.json`, made with `python -m evals.routing.label`). The prompts cover the Research agent (9), the Patent agent (8), including the brief's two example requests and unclear requests that must get a clarifying question (5).

Run on 4 Dec 2026:

| Router model | Agreement with Opus labels | Misses |
| --- | --- | --- |
| Haiku 5.5, live (`--mode live --record`) | 22/22 = 100% | none |
| Haiku 5.5, replayed from `backend/evals/routing/recordings/` (`--mode replay`, offline) | 22/22 = 100% | none |
| Fake model (`--mode fake`, the default; the app's own fake rules) | 22/22 = 100% | none |

Opus agreed with the hand-written labels the file held before on all 20 prompts.

The fake model is a rule set for offline runs. It routes on keywords: patent words go to Patent, market and competitor words to Research, and a message with neither gets one clarifying question (it used to send every such message to Research, so "hello" started a full Research run). The clarify path through the app is tested in `backend/tests/e2e/test_questions_in_the_app.py` (R04). The keyword list was written with the first 20 prompts in view, so the fake row shows the clarify path works and says little about prompts nobody has seen. Replay mode gives the real router's answers offline, without a key.

Update, 4 Dec: a live chat test routed the brief's own Patent example ("Which of our inventions should we take to a patent attorney, and why?") to a clarifying question, because the Patent agent's purpose did not say the engineering notes are already in the workspace. The manifest description now says so; the brief's two examples were added (p21, p22), Opus relabelled all 22, and the live and replayed router agree on 22/22. The recorded Claude run was re-recorded, since agent purposes are part of the routed inputs.
