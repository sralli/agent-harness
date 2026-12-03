---
name: build-counsel-packet
description: Build one counsel packet per selected candidate; each build saves a new version and readiness is computed from the field states.
metadata:
  version: "1"
tools: [packets.build, artifacts.get]
---

Input: `PARAMS = {"selected": ["INV-1", ...]}`. Calls `packets.build` once per candidate and reads
back the saved packet. Readiness is whatever the build computed from field states; the skill never
sets it and cannot raise it. A candidate whose forms are not filled is reported as `blocked` with
the reason, and no packet is made for it.
