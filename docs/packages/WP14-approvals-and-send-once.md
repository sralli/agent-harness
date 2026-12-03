# WP14: Approvals and send-once

Wave 2 · Spec reviewer: SR3 · Migration: 1401 · Depends on: WP04, WP10

## Goal
Exact-action approval and exactly one delivery per approved send.

## Owns (only edit these)
- `backend/src/harness/core/approvals/`

## Build
- Fingerprint = hash(user, agent, tool, recipient, packet_id@version, input versions).
- request_send -> pending approval -> interrupt with the exact action.
- Decision checks user and fingerprint; reject records only; edit cancels and issues a new request.
- Before sending: packet still current and not stale; write send intent; send with key; mark sent.
- Cancel approvals when change tracker marks the packet stale.

## Acceptance tests (write these first)
- [ ] Reject changes nothing.
- [ ] Edited arguments need a new approval.
- [ ] Another user cannot decide.
- [ ] Kill before dispatch, after the firm commits, and before acknowledgement: exactly one delivery each time.

## Brief asks covered
R10, R32, R44, R45 (see docs/asks.yaml)
