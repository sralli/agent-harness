# WP02: AG-UI endpoint and sessions

Wave 1 · Spec reviewer: SR1 · Migration: 0201 · Depends on: WP00, WP01

## Goal
The only door in: start or resume runs, stream replies, cards and tracker events over AG-UI.

## Owns (only edit these)
- `backend/src/harness/api/agui/`

## Build
- Wrap the root graph with ag-ui-langgraph (pin version); emit the structured interrupt outcome.
- On each request: verify owner; if the thread has a pending interrupt, resume it with the answer; otherwise hand to the router.
- Map step_records to STATE_SNAPSHOT/STATE_DELTA and artifact and code events to CUSTOM events (architecture section 10).
- `GET /runs/{id}/history` returns saved step records so the tracker can load before subscribing.

## Acceptance tests (write these first)
- [ ] A reply to a paused question resumes the same step, never starts a new run.
- [ ] Events for a run arrive in order with step ids.
- [ ] History endpoint returns the same steps the stream produced.

## Brief asks covered
R1, R36, R53, R57 (see docs/asks.yaml)

## Not in this package
- The frontend (WP11, WP23).
