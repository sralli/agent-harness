---
name: scope-research
metadata:
  version: "1"
description: Establish customer segment, geography and research boundary from the venture overview. Asks only material questions.
tools: [docs.read, artifacts.save]
---

Reads `venture/overview` and saves a `research-scope` artifact with `segment`, `geography` and `boundary`.
A field the document does not state is `{"state": "unknown"}` and gets one question. A field that is known
gets no question. Never guess a missing field. The result string is the scope JSON.
