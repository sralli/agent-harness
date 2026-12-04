# WP04: Tool door

Wave 1 · Spec reviewer: SR3 · Migration: 0401 · Depends on: WP00

## Goal
Every tool call passes one gateway: permission, call key, reuse, budget, timeout, safe retry, logging, source snapshots.

## Owns (only edit these)
- `backend/src/harness/core/gateway/`

## Build
- Implement ToolPort per architecture section 7, in that order.
- Call key = hash(run, step, code_hash, call position, canonical args).
- Reuse a logged result for the same key; charge budget only for real attempts.
- Retry at most 2 times, only for safe_to_repeat tools; an unsafe timeout becomes `unknown`.
- Log denied calls too. Save fetched pages as sources with content hash.
- Results are returned wrapped as data, never merged into instructions.

## Acceptance tests (write these first)
- [ ] Denied tool: no effect, a logged denial, a readable error.
- [ ] Same call key twice: one execution.
- [ ] Timeout on a safe tool retries twice then fails as partial; on an unsafe tool marks unknown.
- [ ] Budget exhausted stops the run as partial with work saved.

## Brief asks covered
R5, R7, R8, R40, R41, R9 (see docs/asks.yaml)

## Not in this package
- Sends and approvals (WP14).
