# WP23: Live tracker

Wave 2 · Spec reviewer: SR1 · Migration: none · Depends on: WP02, WP11

## Goal
Panel beside the chat: Steps, Outputs, Activity, Why.

## Owns (only edit these)
- `frontend/components/tracker/`

## Build
- Steps: live status, blocker, input versions, next action per step.
- Outputs: tables, matrix, forms, packets with fresh, stale, blocked marks; v1 against v2 view.
- Activity: current skill and code, each SDK call, sub-agent lanes, model mode badge.
- Why?: click a claim to open its excerpt.
- Loads history first, then subscribes; after a restart shows what resumed and settled.

## Acceptance tests (write these first)
- [ ] A run's tracker after reload matches the one seen live.
- [ ] Stale and blocked marks appear within a second of the event.

## Brief asks covered
R57, R49, R9, R37 (see docs/asks.yaml)
