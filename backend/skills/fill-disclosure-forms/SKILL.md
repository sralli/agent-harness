---
name: fill-disclosure-forms
description: Save the selection, then fill the disclosure form and the filing worksheet for each selected candidate from the source facts.
metadata:
  version: "1"
code: script  # D41: counsel forms are filled and sent by the tested script
tools: [docs.list, docs.read, patents.search, patents.fetch, artifacts.save, forms.fill]
outputs:
  - kind: selection
    required: false
    fields: [candidates]
    rules:
      - {name: min_items, at: [candidates]}
  - kind: form
    required: false
    fields: [form, fields]
    rules:
      - {name: no_empty_strings, at: ["fields{}"]}
---

Input: `PARAMS = {"selected": ["INV-1", ...]}`, set by the loop from the user's answer, and
optionally `"save_selection": false` (a recheck refills some forms and keeps the person's own
selection as it is). With no selection the skill saves nothing and says so.

1. Saves a `selection` artifact (a new version when the choice changes) before any form.
2. For each selected candidate calls `forms.fill` for `disclosure_form:<id>` and
   `filing_worksheet:<id>`. A field with no source fact is left out, so the tool marks it missing.
   The technical explanation is left out when the note says a mechanism detail is missing.
   Fields that need counsel (contributors, disclosure history, ownership, jurisdictions) are filled
   with facts only; the tool marks them needs-counsel.
