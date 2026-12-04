# WP11: Chat UI

Wave 1 · Spec reviewer: SR1 · Migration: none · Depends on: WP00

## Goal
Next.js chat over AG-UI with generative cards drawn by Vercel AI Elements.

## Owns (only edit these)
- `frontend/app/(chat)/`
- `frontend/components/cards/`

## Build
- Sign-in and sign-up screens.
- AG-UI client; stream text; show the agent badge.
- Cards: question card (from responseSchema), approval card (tool, recipient, packet version, approve, reject, edit), recommendation table, competitor table.
- Resume after reload: test on day one and note the result in the PR.

## Acceptance tests (write these first)
- [ ] Answering a question card resumes the paused run.
- [ ] Approve, reject and edit send the right resume payloads.
- [ ] A reload mid-run reconnects and shows history.

## Brief asks covered
R1, R3, R10, R44, R53 (see docs/asks.yaml)

## Not in this package
- The tracker panel (WP23).
