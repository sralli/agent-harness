# WP16: Research skills A

Wave 2 · Spec reviewer: SR6 · Migration: none · Depends on: WP03, WP06, WP08

## Goal
Scope, find competitors and alternatives, merge duplicates, check pages.

## Owns (only edit these)
- `backend/skills/scope-research/`
- `backend/skills/find-competitors/`
- `backend/skills/resolve-companies/`
- `backend/skills/check-pages/`

## Build
- Each skill: SKILL.md plus tested scripts using harness_sdk only.
- scope-research asks only material questions.
- resolve-companies merges by domain then name.
- check-pages fetches product and pricing pages; a failed fetch marks the company unverified.

## Acceptance tests (write these first)
- [ ] The duplicate company in fixtures becomes one row.
- [ ] The failing page is unverified, never a fact.
- [ ] Snippets never become findings.

## Brief asks covered
R15, R16, R17 (see docs/asks.yaml)
