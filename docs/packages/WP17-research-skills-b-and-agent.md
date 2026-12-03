# WP17: Research skills B and agent

Wave 2 · Spec reviewer: SR6 · Migration: none · Depends on: WP16, WP10

## Goal
Customer voice, typed findings, the competitor table, one experiment, and the Research agent folder with phases and gates.

## Owns (only edit these)
- `backend/skills/voice-of-customer/`
- `backend/skills/type-findings/`
- `backend/skills/build-competitor-matrix/`
- `backend/skills/propose-experiment/`
- `backend/agents/research/`

## Build
- voice-of-customer reports 'n of N reviews read', keeps ids, dates, regions, units; no prevalence claims.
- type-findings labels fact, vendor claim, inference, unknown; keeps conflicts side by side.
- build-competitor-matrix: every cell has an excerpt or Unknown.
- propose-experiment labels thresholds as proposals.
- agents/research/agent.yaml with the phases and gates in architecture section 5.

## Acceptance tests (write these first)
- [ ] The conflicting price shows both values with sources.
- [ ] The missing keyword volume stays Unknown.
- [ ] The research run produces the golden output from WP07.

## Brief asks covered
R18, R19, R20, R21, R12 (see docs/asks.yaml)
