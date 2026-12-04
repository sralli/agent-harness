---
name: resolve-companies
metadata:
  version: "1"
description: Merge duplicate search results into one row per company, by domain first and then by name.
tools: [products.search, companies.resolve, artifacts.save]
outputs:
  - kind: company-list
    fields: [companies, manual_alternatives]
    grounded:
      - {at: "companies[]", require: [name, domains, urls, result_ids]}
      - {at: "manual_alternatives[]", require: [name, url, result_ids]}
    rules:
      - {name: min_items, at: [companies]}
      - {name: unique, at: ["companies[].name"]}
---

Competitor leads that share a web domain (ignoring `www.`, query strings and paths) become one company.
Remaining clusters are merged by name through `companies.resolve`. Manual alternatives are listed
separately and are never merged by domain. Saves a `company-list` artifact; each row keeps the
`result_ids` it came from.
