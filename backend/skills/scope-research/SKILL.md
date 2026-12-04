---
name: scope-research
metadata:
  version: "1"
description: Establish customer segment, geography and research boundary from the venture overview. Asks only material questions.
tools: [docs.read, artifacts.save]
inputs: [request, answers]
outputs:
  - kind: research-scope
    fields: [segment, geography, boundary, questions]
    grounded:
      - {at: "segment|geography|boundary", state_key: state, states: {known: [value], unknown: []}}
---

Reads `venture/overview` and saves a `research-scope` artifact with `segment`, `geography` and `boundary`.
A field the document does not state is looked for in the request (`... for <segment> in <geography>`)
and in the person's earlier answers (`PARAMS`); one still missing is `{"state": "unknown"}` and gets one
question. A field that is known gets no question. Never guess a missing field. The result string is the
scope JSON; when a field is missing it also carries `question` and `options`, so the loop asks the person
and runs the skill again with the answer.
