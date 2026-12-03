# WP08: Fixture tools and mock firm

Wave 1 · Spec reviewer: SR4 · Migration: 0801 · Depends on: WP00, WP07

## Goal
Implement every tool in the catalog over the fixtures, plus the mock patent firm.

## Owns (only edit these)
- `backend/src/harness/adapters/tools/`
- `backend/src/harness/adapters/counsel/`

## Build
- docs.*, products.search, pages.fetch (with the failing page), companies.resolve, reviews.query, keywords.query, patents.search/fetch/family, evidence.excerpt, artifacts.*, forms.fill/validate, packets.build.
- Fault injection switches for tests: timeout, duplicate delivery, late commit.
- Mock patent firm: accepts a packet with a send key; returns the earlier delivery for a repeated key; can be queried by key.

## Acceptance tests (write these first)
- [ ] Same inputs give the same outputs every time.
- [ ] Replacing a fixture file changes the tool output on the next call.
- [ ] The mock firm records one delivery per key under repeated and concurrent sends.

## Brief asks covered
R5, R17, R18, R24, R29, R45 (see docs/asks.yaml)

## Not in this package
- Policy and logging (WP04).
