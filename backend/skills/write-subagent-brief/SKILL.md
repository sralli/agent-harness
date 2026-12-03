---
name: write-subagent-brief
metadata:
  version: "1"
description: "Build a read-only sub-agent brief with a goal, inputs, allowed tools and an output shape."
agents: [research, patent]
tools: []
---

Call `write_brief(goal, inputs, tools, output_fields)` from `scripts/run.py`. Only tools on the read-only list are allowed; anything else is refused, so sub-agents stay read-only. The brief is deterministic, so the same brief hashes to the same subtask id.
