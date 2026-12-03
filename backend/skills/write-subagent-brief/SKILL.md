---
name: write-subagent-brief
metadata:
  version: "1"
description: "Build a read-only sub-agent brief with a goal, inputs, allowed tools and an output shape."
agents: [research, patent]
tools: []
---

Call `write_brief(goal, inputs, tools, output_fields)` from `subagent_brief.py`. Write tools are refused: sub-agents are read-only. The brief is deterministic, so the same brief hashes to the same subtask id.
