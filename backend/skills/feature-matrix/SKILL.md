---
name: feature-matrix
description: Compare each invention's mechanism features with each reference family, one cell per pair, each cell with an excerpt.
metadata:
  version: "1"
tools: [docs.list, docs.read, patents.search, patents.fetch, artifacts.save]
outputs:
  - kind: feature-matrix
    fields: [rows, unverified_publications]
    grounded:
      - {at: "rows[]", require: [invention_id, feature, cells]}
      - at: "rows[].cells{}"
        state_key: state
        states:
          disclosed: [excerpt, excerpt_source]
          unclear: [excerpt, excerpt_source]
          not_found_in_text_reviewed: [excerpt, excerpt_source, scope]
          unverified: [excerpt, scope]
---

Saves one `feature-matrix` artifact. A feature is one sentence of the invention's mechanism. A
cell is one of:

* `disclosed`: the reviewed text of a family member matches the feature; the excerpt is that text.
* `not_found_in_text_reviewed`: nothing matched. The cell names its `scope` (the publication ids
  and which parts were read: abstract and independent claims). It never says "absent".
* `unclear`: a partial match, or the invention's own detail is missing (the excerpt is the note's
  own line). A feature the note marks MISSING is always `unclear`.
* `unverified`: no publication of the family could be fetched. The failed ids are also saved at
  the top level as `unverified_publications`; a failed fetch is never read as "not found".

Technical overlap is `disclosed` cells; missing features are the other cells. The matching is a
word-overlap rule, so counsel must confirm every cell.
