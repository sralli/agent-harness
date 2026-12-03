---
name: explain-change
metadata:
  version: "1"
description: "Explain a change between version 1 and version 2 of an artifact: every changed field, old and new value, and the input that changed it."
agents: [research, patent]
tools: []
---

Call `explain(old, new, causes)` from `explain_change.py`. `causes` maps a field name to the input (name@version) that changed it. Every changed field is listed. A changed field with no known cause is reported with cause `Unknown`, never guessed.
