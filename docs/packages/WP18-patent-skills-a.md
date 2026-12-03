# WP18: Patent skills A

Wave 2 · Spec reviewer: SR6 · Migration: none · Depends on: WP03, WP06, WP08

## Goal
Extract inventions, ask about gaps, find prior art, build the feature matrix.

## Owns (only edit these)
- `backend/skills/invention-intake/`
- `backend/skills/gap-questions/`
- `backend/skills/prior-art-search/`
- `backend/skills/feature-matrix/`

## Build
- invention-intake extracts problem, mechanism, alternatives, contributors, dated disclosures.
- gap-questions names the candidate and the missing field.
- prior-art-search fetches independent claims, groups families, keeps member differences and exact status text.
- feature-matrix cells: disclosed, not found in text reviewed (with scope), unclear; each with excerpt.

## Acceptance tests (write these first)
- [ ] The deliberately missing detail produces a question, never a guess.
- [ ] The two-member family stays one family with both statuses visible.
- [ ] No cell says 'absent' without a reviewed scope.

## Brief asks covered
R22, R23, R24, R25 (see docs/asks.yaml)
