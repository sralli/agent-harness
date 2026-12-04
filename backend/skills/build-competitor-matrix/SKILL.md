---
name: build-competitor-matrix
metadata:
  version: "1"
description: Build the competitor table and linked source list. Every cell carries an excerpt or says Unknown.
tools: [products.search, pages.fetch, companies.resolve, evidence.excerpt, artifacts.save]
outputs:
  - kind: competitor-matrix
    fields: [columns, rows, sources]
    grounded:
      - {at: "rows[]", require: [company, result_ids]}
      - at: "rows[].product|region|price|claim|sensing"
        state_key: state
        states: {excerpt: [value, excerpt, excerpt_id, source_id, result_id], conflict: [values], unverified: [reason], unknown: [reason]}
      - at: "rows[].product|region|price|claim|sensing.values[]"
        state_key: state
        states: {excerpt: [value, excerpt, excerpt_id, source_id, result_id]}
      - at: "sources[]"
        require: [url, result_id]
        state_key: status
        states: {fetched: [source_id], unverified: [reason]}
    rules:
      - {name: min_items, at: [rows]}
      - {name: unique, at: ["rows[].company"]}
      - {name: unverified_cells_have_source, at: ["rows[].product|region|price|claim|sensing"]}
---

Saves one `competitor-matrix` artifact with a row per unique company and the columns product, region,
price, claim and sensing. Each cell is one of:

* `excerpt`: the value, the exact sentence it came from and its `excerpt_id`, `source_id`, `result_id`.
* `conflict`: two or more different values from different pages, each with its own excerpt. Both stay.
* `unverified`: a page of the company failed to fetch and the cell is not stated by a fetched page; the reason is kept.
* `unknown`: the pages reviewed do not say.

`sources` is the linked source list: each page with its `result_id`, `source_id` and the search
results merged into it, or its failure reason.
