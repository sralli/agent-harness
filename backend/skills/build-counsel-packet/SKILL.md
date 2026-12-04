---
name: build-counsel-packet
description: Build one counsel packet per selected candidate; each build saves a new version and readiness is computed from the field states.
metadata:
  version: "1"
code: script  # D41: counsel forms are filled and sent by the tested script
tools: [packets.build, artifacts.get]
outputs:
  - kind: counsel_packet
    required: false
    fields: [candidate, forms, readiness]
    grounded:
      - {at: "forms[]", require: [form, ref, fields]}
    rules:
      - {name: enum, at: [readiness], values: [draft, needs_counsel, ready]}
      - {name: enum, at: ["forms[].fields{}"], values: [complete, missing, needs_counsel]}
      - {name: readiness_from_fields, at: ["$"]}
---

Input: `PARAMS = {"selected": ["INV-1", ...]}`. Calls `packets.build` once per candidate and reads
back the saved packet. Readiness is whatever the build computed from field states; the skill never
sets it and cannot raise it. A candidate whose forms are not filled is reported as `blocked` with
the reason, and no packet is made for it.
