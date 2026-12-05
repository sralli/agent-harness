---
name: spec-review
description: Review a package PR against its package file, the client brief and docs/asks.yaml. Use when reviewing any PR titled WPnn.
---

# Spec review

1. Open the PR's package file `docs/process/packages/WPnn-*.md`. List its acceptance tests and brief asks.
2. For each acceptance test: find the test in the diff, read it, run it (`uv run pytest -k <name>`). A test that does not test the stated behaviour counts as missing.
3. For each brief ask the package claims: open `backend/tests/asks/test_rNN_*.py`. It must be real (no xfail) and must exercise this package's behaviour. Check the ask text in `docs/brief.md` and confirm the behaviour matches the brief's words, not a weaker version.
4. Read the diff for anything that contradicts the brief, in particular:
   - permissions or approvals enforced only by a prompt
   - missing values stored as 0, "" or None
   - a send possible without a stored approval for the exact packet version
   - a selection treated as permission to send
   - legal opinion wording in any output
   - snippets used as evidence
5. Check the PR touched only folders the package owns. Shared-file changes must be requested, not made.
6. Run `make check` on the branch.
7. Post one PR comment. First line exactly `SPEC APPROVED` if every item passes, otherwise `SPEC CHANGES REQUESTED` followed by a numbered list; each item quotes the package file or the brief line it fails.
