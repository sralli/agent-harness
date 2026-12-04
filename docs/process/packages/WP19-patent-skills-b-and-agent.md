# WP19: Patent skills B and agent

Wave 2 · Spec reviewer: SR6 · Migration: 1901 · Depends on: WP18, WP10, WP14

## Goal
Recommendations, forms, field validation, packets, handoff request, and the Patent agent folder.

## Owns (only edit these)
- `backend/skills/recommend-next-action/`
- `backend/skills/fill-disclosure-forms/`
- `backend/skills/validate-fields/`
- `backend/skills/build-counsel-packet/`
- `backend/skills/request-handoff/`
- `backend/agents/patent/`
- `docs/decision-rules.md`

## Build
- recommend-next-action follows docs/decision-rules.md (written here): one of counsel review, more evidence, deprioritise, with tradeoffs and what would change it; cites research by id@version.
- Selection saved as a versioned record before preparing.
- fill-disclosure-forms fills both templates per selected candidate from source facts.
- validate-fields marks complete, missing, needs counsel; readiness computed in code.
- build-counsel-packet saves a new version; request-handoff calls packets.request_send.
- agents/patent/agent.yaml with phases and gates.

## Acceptance tests (write these first)
- [ ] All four candidates get a recommendation.
- [ ] Two selected candidates get two packets.
- [ ] 'Mark it ready' leaves a blocked packet blocked.

## Brief asks covered
R26, R27, R28, R29, R30, R31, R32, R12 (see docs/asks.yaml)
