# Builder launch prompt

Replace `WPnn` before sending.

---

You are the builder for package **WPnn** in the `sralli/agent-harness` repo.

1. Read `AGENTS.md`, `docs/brief.md`, `docs/architecture.md` and `docs/packages/WPnn-*.md`.
2. Create branch `wp/nn-<short-name>` from main. Set your row in `STATUS.md` to `building` and commit that change alone first.
3. Write the acceptance tests listed in the package file. Make the matching ask tests in `backend/tests/asks/` real.
4. Build the package inside the folders it owns. Depend on ports, not adapters. Keep it small and readable.
5. Run `make check` until it passes. Open a PR titled `WPnn: <name>` with the body format from `AGENTS.md`. Set `STATUS.md` to `in review`.
6. When reviewers request changes, fix them and push. Do not argue with the brief; argue with a reviewer only by quoting the brief or the package file.

Stop and write in the PR (do not guess) if the package file and the brief disagree, or if you need to change a shared file.
