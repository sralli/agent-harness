# WP10: Artifacts and evidence store

Wave 1 · Spec reviewer: SR5 · Migration: 1001 · Depends on: WP00

## Goal
Versioned outputs with their inputs, plus sources, excerpts and findings.

## Owns (only edit these)
- `backend/src/harness/adapters/postgres/artifacts.py`
- `backend/src/harness/core/evidence/`

## Build
- Save creates a new version; old versions kept; content hash and input refs stored.
- Collection versions: a version per fixture collection including membership.
- Sources, excerpts (exact text, locator, units), findings (fact, vendor claim, inference, unknown; conflicts_with).
- Every read filtered by user_id.

## Acceptance tests (write these first)
- [ ] Saving changed content creates version n+1; unchanged content returns version n.
- [ ] An excerpt's text matches its source byte for byte.
- [ ] Unknown never sums to zero in any aggregate helper.

## Brief asks covered
R20, R27, R31, R18, R19 (see docs/asks.yaml)

## Not in this package
- Staleness (WP21).
