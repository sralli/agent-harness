---
name: check-pages
metadata:
  version: "1"
description: Fetch each company's product and pricing pages. A page that fails to fetch marks the company unverified.
tools: [products.search, pages.fetch, companies.resolve, artifacts.save]
outputs:
  - kind: page-check
    shape: list
    grounded:
      - {at: "[]", require: [name, status, pages]}
      - at: "[].pages[]"
        require: [url]
        state_key: status
        states: {verified: [source_id, content_hash], unverified: [reason]}
    rules:
      - {name: enum, at: ["[].status"], values: [verified, unverified]}
      - {name: company_status_from_pages, at: ["[]"]}
---

For each unique company, fetches its product and pricing pages (one fetch per distinct page) and saves a
`page-check` artifact. A fetched page gives `status: "verified"` with its `source_id` and
`content_hash`. A failed fetch gives `status: "unverified"` with the reason, and no source id, so nothing
can be cited from it. One failed page makes the whole company `unverified` (its other pages keep
their source ids) and its `failed_urls` appear in the result's `unverified` list. Search snippets are never copied into the result.
