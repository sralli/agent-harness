# WP24: Adversarial and end-to-end tests

Wave 3 · Spec reviewer: SR5 · Migration: none · Depends on: WP12, WP14, WP15, WP17, WP19, WP21, WP22

## Goal
Every test the brief names, passing, and the coverage report green.

## Owns (only edit these)
- `backend/tests/e2e/`
- `backend/tests/asks/ (finish any still xfail)`

## Build
- The eight named cases in the brief's 'Show that it works' section.
- Plugin added without runtime edits; blocked tool; isolation; approvals; restart.
- One replay test of the recorded Claude run (skipped until recordings exist).
- Network guard and secret scan over logs and recordings.

## Acceptance tests (write these first)
- [ ] `make coverage` shows every brief ask R1 to R50 with at least one passing test.

## Brief asks covered
R47, R46, R43 (see docs/asks.yaml)
