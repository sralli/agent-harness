---
name: demo-echo
metadata:
  version: "1"
description: Demo skill for the spine. Saves one note as an artifact through the SDK.
agents: [research, patent]
tools: [artifacts.save]
outputs:
  - kind: demo-note
    shape: text
---

Saves a single `demo-note` artifact. Used by the thin end-to-end path only.
