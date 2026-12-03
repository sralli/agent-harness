# WP06: SDK generator and tool schemas

Wave 1 · Spec reviewer: SR2 · Migration: none · Depends on: WP00

## Goal
Generate the typed Python SDK and the tool schema docs from the tool catalog.

## Owns (only edit these)
- `backend/harness_sdk/`
- `scripts/gen_sdk.py`
- `docs/tool-schemas.md`

## Build
- Generate one module per tool group (docs, products, pages, companies, reviews, keywords, patents, evidence, artifacts, forms, packets) with typed functions and docstrings.
- `packets.request_send` returns `ApprovalRequired`, never a delivery.
- Per-agent SDK view: only allowed modules are importable.
- Generate docs/tool-schemas.md (JSON Schema for each tool).

## Acceptance tests (write these first)
- [ ] Regenerating from an unchanged catalog produces no diff.
- [ ] pyright strict passes on the generated SDK.
- [ ] Importing a module the agent lacks fails with a clear error.

## Brief asks covered
R58, R52 (see docs/asks.yaml)

## Not in this package
- Tool behaviour (WP08).
