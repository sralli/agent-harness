# WP20: Shared skills

Wave 2 · Spec reviewer: SR6 · Migration: none · Depends on: WP03, WP06

## Goal
Skills both agents use.

## Owns (only edit these)
- `backend/skills/cite-excerpt/`
- `backend/skills/explain-change/`
- `backend/skills/partial-result-report/`
- `backend/skills/legal-boundary-check/`
- `backend/skills/write-subagent-brief/`
- `backend/skills/merge-and-verify/`

## Build
- cite-excerpt, explain-change (v1 against v2 with reasons), partial-result-report (what is missing and why), legal-boundary-check (flags patentability, freedom-to-operate, claim drafting, deadline wording), write-subagent-brief, merge-and-verify.

## Acceptance tests (write these first)
- [ ] legal-boundary-check blocks a draft containing an opinion phrase from its test list.
- [ ] explain-change names every changed field and the input that changed it.

## Brief asks covered
R33, R38, R48 (see docs/asks.yaml)
