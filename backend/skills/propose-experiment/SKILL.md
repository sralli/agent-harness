---
name: propose-experiment
metadata:
  version: "1"
description: Propose one experiment from the review themes and the price conflict. Every threshold is labelled a proposal.
tools: [reviews.query, artifacts.save]
outputs:
  - kind: experiment
    fields: [label, design, thresholds, thresholds_are]
    rules:
      - {name: enum, at: [label], values: [proposal]}
      - {name: contains, at: [thresholds_are], values: [proposal]}
      - {name: experiment_reading_rules}
      - {name: no_legal_words, at: [design, hypothesis, measure, support_if, against_if, otherwise, thresholds_are]}
---

Saves one `experiment` artifact with `label: "proposal"`. The design pairs the most-cited review
theme with price. Thresholds are in `thresholds` and `thresholds_are` says "a proposal; nothing measured yet":
they are starting points for the owner to change, not results. Nothing in it claims the test was run.
