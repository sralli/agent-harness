# WP09: Model switch

Wave 1 · Spec reviewer: SR4 · Migration: 0901 · Depends on: WP00

## Goal
One ModelPort with fake, replay and live modes, and step-answer reuse after a crash.

## Owns (only edit these)
- `backend/src/harness/adapters/models/`
- `backend/src/harness/core/models/`

## Build
- Purposes and output schemas from architecture section 8.
- Before any mode: reuse model_calls for this step and attempt.
- Replay store under recordings/ keyed by call key; missing key raises ReplayMismatch.
- Live adapter for Claude (Sonnet 5.5, Haiku 5.5) via the LangChain Anthropic chat model; keys only from env; `--record` writes recordings; optional advisor setting off by default.
- Fake engine framework: a registry of rule functions per purpose (rules themselves in WP22).

## Acceptance tests (write these first)
- [ ] A rerun of a crashed step returns the identical recorded answer.
- [ ] Replay with a changed input fails loudly.
- [ ] Recordings never contain an API key (secret scan).

## Brief asks covered
R39, R54, R5 (see docs/asks.yaml)

## Not in this package
- Fake rules (WP22).
