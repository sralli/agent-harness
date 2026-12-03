# WP01: Login and ownership

Wave 1 · Spec reviewer: SR1 · Migration: 0101 · Depends on: WP00

## Goal
FastAPI Users on Postgres with sign-up, sign-in, two seeded demo users, and an ownership guard every endpoint uses.

## Owns (only edit these)
- `backend/src/harness/adapters/auth/`
- `backend/src/harness/api/auth_routes.py`

## Build
- Pin fastapi-users to an exact version (upstream is in maintenance mode).
- JWT strategy; token required on every API and AG-UI request.
- `require_owner(thread_id)` dependency used by every route that reads or writes a thread, artifact, approval or step.
- Seed script creating `founder@demo.local` and `colleague@demo.local` with passwords from env or a dev default printed once.

## Acceptance tests (write these first)
- [ ] A new sign-up sees no runs, artifacts or approvals.
- [ ] User B gets 404 for user A's thread, artifact, approval and step endpoints.
- [ ] A request without a token or with a tampered token gets 401.

## Brief asks covered
R42, R56 (see docs/asks.yaml)

## Not in this package
- Password reset, email verification, OAuth.
