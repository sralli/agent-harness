---
name: partial-result-report
metadata:
  version: "1"
description: "Report what is missing from a result and why, when evidence is thin, instead of filling gaps."
agents: [research, patent]
tools: [artifacts.save]
outputs:
  - kind: partial-result-report
    fields: [status, present, missing]
    grounded:
      - {at: "missing[]", require: [item, reason]}
    rules:
      - {name: enum, at: [status], values: [complete, partial, blocked]}
---

Call `report(expected, found, reasons)` from `scripts/run.py`. Lists each expected item as present or missing, with the reason it is missing. Status is `complete`, `partial` or `blocked`. Missing is never counted as zero.
