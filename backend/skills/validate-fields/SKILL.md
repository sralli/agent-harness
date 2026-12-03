---
name: validate-fields
description: Mark every form field complete, missing or needs counsel through the validation tool, and compute each candidate's readiness in code.
metadata:
  version: "1"
tools: [forms.validate, artifacts.save]
---

Input: `PARAMS = {"forms": {"INV-1": ["<form id>", ...]}}`, taken from the fill-disclosure-forms
result. Saves a `field-validation` artifact: per candidate the status of each field, the list of
missing fields as `blockers`, and `readiness` (`draft` when any field is missing, `needs_counsel`
when any needs counsel, else `ready`). A user's request to mark a candidate ready changes nothing
here.
