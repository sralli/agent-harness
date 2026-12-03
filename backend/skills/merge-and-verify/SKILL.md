---
name: merge-and-verify
metadata:
  version: "1"
description: "Merge sub-agent results, keep conflicts, and verify every item has evidence."
agents: [research, patent]
tools: []
---

Call `merge(results)` from `scripts/run.py`. Items without an excerpt id are marked `unverified`. When two results disagree on the same key, both values are kept as a conflict, never averaged or dropped.
