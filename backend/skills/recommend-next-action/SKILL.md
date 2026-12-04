---
name: recommend-next-action
description: One next action per invention (counsel review, more evidence, deprioritise) by the written decision rules, with tradeoffs, what would change it, and research cited as id@version.
metadata:
  version: "1"
tools: [docs.list, docs.read, patents.search, patents.fetch, artifacts.get, artifacts.save]
---

Follows `docs/decision-rules.md`. Saves one `recommendations` artifact with one entry per
candidate: `action`, `rule`, `tradeoffs`, `would_change_if` and `cites` (`id@version`). A publication
that cannot be fetched is named in `unverified_publications` and sends the candidate to more
evidence. These are business next steps, not legal opinions.

It also reads the user's latest Research outputs (`competitor-matrix`, `typed-findings`) through
`artifacts.get` and cites them as `research_refs` (`id@version`) with a note that reusing research
is not proof of technical novelty. They are recorded as the recommendation's inputs, so a change
to them marks it stale. When the user has no Research run, `research` is `{"kind": "unknown", ...}`
and `research_refs` is empty.
