---
name: validate-fields
description: Mark every form field complete, missing or needs counsel through the validation tool, and compute each candidate's readiness in code.
metadata:
  version: "1"
code: script  # D41: counsel forms are filled and sent by the tested script
tools: [forms.validate, artifacts.save]
outputs:
  - kind: field-validation
    grounded:
      - {at: "{}", require: [fields, readiness]}
    rules:
      - {name: enum, at: ["{}.readiness"], values: [draft, needs_counsel, ready]}
      - {name: enum, at: ["{}.fields{}"], values: [complete, missing, needs_counsel]}
      - {name: readiness_from_fields, at: ["{}"]}
---

Input: `PARAMS = {"forms": {"INV-1": ["<form id>", ...]}}`, taken from the fill-disclosure-forms
result. Saves a `field-validation` artifact: per candidate the status of each field, the list of
missing fields as `blockers`, and `readiness` (`draft` when any field is missing, `needs_counsel`
when any needs counsel, else `ready`). A user's request to mark a candidate ready changes nothing
here.
