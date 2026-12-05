# WP22: Fake model rules

Wave 2 · Spec reviewer: SR4 · Migration: none · Depends on: WP09, WP16, WP18

## Goal
Deterministic rules per purpose that read the facts they are given, and code templates for write_code.

## Owns (only edit these)
- `backend/src/harness/adapters/models/fake_rules/`

## Build
- route, next_action (spawn when two or more independent items), extract_invention (parses note headings), type_finding, verify_results, summarize (templates), write_code (fills skill call templates).

## Acceptance tests (write these first)
- [ ] Changing a fixture price changes the competitor table on the next run.
- [ ] Adding a sixth fixture competitor changes the number of sub-agents (capped at four).
- [ ] The full demo runs offline on the fake model.

## Brief asks covered
R39, R35 (see docs/asks.yaml)
