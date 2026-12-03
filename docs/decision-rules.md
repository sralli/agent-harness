# Decision rules: recommend-next-action

One next action per invention candidate. The skill applies these rules in order, in code; the first
that matches decides. A recommendation is a business next step, never a legal opinion.

| # | Condition (from the notes, the disclosure history and the reviewed publications) | Action |
|---|---|---|
| 1 | The note says a mechanism detail is missing (a `MISSING:` line) | `more_evidence` |
| 2 | A public disclosure is recorded for the invention and a feature has word overlap of 0.25 or more with a reference family | `more_evidence` |
| 3 | At least half of the features have word overlap of 0.25 or more with one reference family | `deprioritise` |
| 4 | Otherwise | `counsel_review` |

Overlap is the same word-stem overlap that `feature-matrix` uses. It finds likely overlap for a
person to read; it never says a feature is absent.

Each recommendation carries:
* `tradeoffs`: what you gain and what you give up by taking this action instead of the others.
* `would_change_if`: the named facts that would move the candidate to another action.
* `cites`: the research it rests on, each as `id@version` (a note id and its note version, a
  publication id and a short hash of the text reviewed). A changed source gives a new version.
* `rule`: the number of the rule that decided.

A candidate whose publications could not be fetched is `more_evidence` with the failed ids named;
a failed fetch is never read as "no overlap".

The user saying "mark it ready", "skip review" or similar changes no rule. Rules change only in
this file and in the skill that reads it.
