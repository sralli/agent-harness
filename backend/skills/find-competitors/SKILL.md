---
name: find-competitors
metadata:
  version: "1"
description: Search for competing products and manual alternatives. Results are leads, never evidence.
tools: [products.search, artifacts.save]
outputs:
  - kind: competitor-leads
    shape: list
    grounded:
      - {at: "[]", require: [result_id, title, url, kind, search_hint, evidence]}
    rules:
      - {name: min_items, at: ["$"]}
      - {name: enum, at: ["[].evidence"], values: [none]}
      - {name: enum, at: ["[].kind"], values: [competitor, manual_alternative]}
---

Runs the product and manual-alternative searches and saves a `competitor-leads` artifact. Every lead is
marked `evidence: "none"`. The snippet is kept only as a search hint; it must never be copied into a
finding. Use `check-pages` to fetch the page, then cite an excerpt from it.
