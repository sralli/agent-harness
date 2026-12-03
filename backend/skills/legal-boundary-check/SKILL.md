---
name: legal-boundary-check
metadata:
  version: "1"
description: "Block a draft that gives a patentability or freedom-to-operate opinion, drafts claims, or words a legal deadline."
agents: [research, patent]
tools: []
---

Call `check(draft)` from `boundary_check.py`. Flags four categories: patentability, freedom_to_operate, claim_drafting, deadline_wording. If anything is flagged the draft is `blocked` and the matching phrases are returned. The agent may only support prioritisation and filing preparation; counsel decides the rest.
