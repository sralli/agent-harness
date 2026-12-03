# WP13: Router and routing eval

Wave 2 · Spec reviewer: SR5 · Migration: none · Depends on: WP03, WP09

## Goal
Cheap model picks the agent or asks one question; an eval measures it against Opus labels.

## Owns (only edit these)
- `backend/src/harness/core/router/`
- `backend/evals/routing/`

## Build
- Route purpose with agent descriptions; one clarifying question when unclear.
- About 20 test prompts; Opus labels recorded once into evals/routing/labels.json.
- `make eval-routing` prints agreement and the misses.

## Acceptance tests (write these first)
- [ ] Three prompts route to research, patent and a question.
- [ ] The eval runs offline from recorded labels.

## Brief asks covered
R2, R4, R55 (see docs/asks.yaml)
