---
name: prior-art-search
description: Fetch publications with independent claims, group them into families and keep each member's differences and exact status text.
metadata:
  version: "1"
tools: [patents.search, patents.family, patents.fetch, artifacts.save]
outputs:
  - kind: prior-art-families
    fields: [families]
    grounded:
      - {at: "families[]", require: [family_id, members]}
      - at: "families[].members[]"
        require: [publication_id, family_id]
        state_key: fetched.kind
        states:
          unverified: [fetched.reason]
          _default: [title, status_wording, source_url, abstract, publication_date, independent_claims]
---

Saves one `prior-art-families` artifact.

* Publications are grouped by family; a family with two members stays one family.
* Each member keeps its own publication id, date, title, abstract, independent claims, status
  wording and every status record (register, wording, as-of date) exactly as the tools returned.
* When registers disagree, `status_conflict` is true and all wordings stay visible.
* `differences` lists what differs between members (claims, date, status, abstract).
* `source_url` is the URL `patents.fetch` returned; when the publication record has none it is the
  tool's own `{"kind": "unknown", ...}`.
* A failed fetch makes that member `{"kind": "unverified", ...}`, never an empty record.
