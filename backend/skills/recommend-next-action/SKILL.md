---
name: recommend-next-action
description: One next action per invention (counsel review, more evidence, deprioritise) by the written decision rules, with tradeoffs, what would change it, and research cited as id@version.
metadata:
  version: "1"
tools: [docs.list, docs.read, patents.search, patents.fetch, artifacts.save]
---

Follows `docs/decision-rules.md`. Saves one `recommendations` artifact with one entry per
candidate: `action`, `rule`, `tradeoffs`, `would_change_if` and `cites` (`id@version`). A publication
that cannot be fetched is named in `unverified_publications` and sends the candidate to more
evidence. These are business next steps, not legal opinions.
