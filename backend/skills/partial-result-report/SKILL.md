---
name: partial-result-report
metadata:
  version: "1"
description: "Report what is missing from a result and why, when evidence is thin, instead of filling gaps."
agents: [research, patent]
tools: [artifacts.save]
---

Call `report(expected, found, reasons)` from `partial_report.py`. Lists each expected item as present or missing, with the reason it is missing. Status is `complete`, `partial` or `blocked`. Missing is never counted as zero.
