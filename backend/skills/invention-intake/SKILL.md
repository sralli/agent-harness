---
name: invention-intake
description: Extract each invention's problem, mechanism, alternatives, contributors and dated disclosures from the engineering notes.
metadata:
  version: "1"
tools: [docs.list, docs.read, artifacts.save]
outputs:
  - kind: "invention-record-*"
    fields: [invention_id, title, source, author, note_date, note_version, contributors, business_priority, disclosures, unknowns, problem, mechanism, alternatives]
    grounded:
      - {at: "unknowns[]", require: [field, reason]}
      - {at: "disclosures[]", require: [disclosure_id, invention_id, date, kind]}
      - at: business_priority
        state_key: kind
        states: {unknown: [reason], _default: [rank, reason, source]}
---

Reads every engineering note (`notes/...`), the contributor records and the disclosure history,
and saves one `invention-record-inv-N` artifact per candidate.

* Every field is copied from the source text. A field the notes do not give is saved as
  `{"kind": "unknown", "reason": ...}`, never an empty string or a guess.
* A `MISSING:` line in a note becomes an entry in `unknowns` (see `gap-questions`).
* Contributors are matched to the contributor records (affiliation, internal or external).
* Disclosures keep their id, date, kind and venue exactly as recorded.
