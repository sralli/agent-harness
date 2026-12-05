# WP25: Demo, README and recording

Wave 3 · Spec reviewer: SR6 · Migration: none · Depends on: WP24

## Goal
One command runs the story; the README explains the design; the owner records the real Claude run.

## Owns (only edit these)
- `README.md`
- `docs/demo.md`
- `scripts/demo.py`
- `recordings/`

## Build
- `make demo`: both agents, reject once, approve v1, add change files, restart, print stale, cancelled and blocked v2.
- README: setup and test commands, architecture, how to add an agent, state tables, tool schemas link, decision rules link, code mode and skills rationale, residual injection risk, limitations, next steps.
- docs/recording.md: how the owner records the live Claude run locally (keys never leave the owner's machine).

## Acceptance tests (write these first)
- [ ] A fresh clone runs `make setup && make demo` offline.
- [ ] README covers every item in the brief's 'What to submit' list.

## Brief asks covered
R50, R48, R34 (see docs/asks.yaml)
