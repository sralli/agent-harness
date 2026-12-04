# WP21: Change tracker and restart recovery

Wave 2 · Spec reviewer: SR3 · Migration: 2101 · Depends on: WP10, WP12, WP14, WP05

## Goal
Reopen only affected work when inputs change; recover cleanly on boot.

## Owns (only edit these)
- `backend/src/harness/core/changes/`
- `backend/src/harness/core/recovery/`

## Build
- Do not build on the spine's CheckpointStore; use LangGraph's saver and the runs table.
- Boot sequence from architecture section 9, run before the API accepts requests.
- Collection version comparison including new members.
- Mark dependent artifacts and steps stale; cancel approvals on affected packets; start a recheck run per affected thread.
- Provenance changes mark work stale even when its text would not change.

## Acceptance tests (write these first)
- [ ] Adding the closer prior art marks self-calibration's comparison, forms, recommendation and packet stale, and nothing of battery-saving sampling or research.
- [ ] The outside contributor raises ownership questions for counsel and blocks readiness.
- [ ] Kill during a form write and during a send; restart; one effect each, no duplicate records.
- [ ] Leftover sandbox containers are removed on boot.

## Brief asks covered
R37, R48, R45, R11 (see docs/asks.yaml)
