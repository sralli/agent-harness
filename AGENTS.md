> Instructions for the coding agents that built this repo; kept as part of the build record. Reviewers start at [README.md](README.md).

# AGENTS.md

Rules for every agent (builder, reviewer, integrator) working in this repo. Read this, `docs/brief.md`, `docs/architecture.md` and your package file in `docs/process/packages/` before writing anything.

## Ground truth
1. `docs/brief.md` is the client's brief. It beats everything else.
2. `docs/architecture.md` is the technical contract. Do not change it in a package PR. Propose changes in your PR description; the integrator and owner decide.
3. `docs/decisions.md` records why things are the way they are. Do not reopen a decision in code.

## Your package
* Work only inside the folders your package owns (listed in its file). If you must touch anything else, stop and ask in your PR.
* Shared files (`pyproject.toml`, `docker-compose.yml`, `Makefile`, `docs/architecture.md`, `backend/src/harness/domain/`, `backend/src/harness/ports/`) are changed only by the integrator. Ask for additions in your PR description.
* Migrations: add exactly one file, `backend/migrations/NNNN_<package>.sql`, using the number in your package file.
* Register tools, skills and routes in your package's own registration module; never edit another package's.

## Code rules (the code reviewer checks these)
* SOLID. One class, one job. Depend on ports (Protocols), never on adapters. New behaviour through new classes, not flags on old ones.
* Typed Python 3.12. `pyright --strict` clean. No `Any` without a comment saying why.
* Pydantic models for every boundary (tool input and output, API bodies, records).
* No globals, no hidden singletons. Pass `StepContext`, `Clock` and `IdFactory` explicitly.
* Missing values use `Unknown` or `Unverified`, never `0`, `""` or `None` as a stand-in.
* Errors: raise typed exceptions from `harness.domain.errors`; never swallow. Expected tool failures become typed results.
* No secrets in code, logs, fixtures or recordings. Keys only from environment variables.
* Skills and agent code import `harness_sdk` and the standard library only.

## Tests
* Write the acceptance tests in your package file first, then the code.
* Each brief ask has a test file in `backend/tests/asks/`. Remove its `xfail` only when the ask is fully covered, in the brief's own words. If your package covers part of an ask, add your test to that ask in `docs/asks.yaml` with `partial: true` and leave the xfail.
* Package-local models live in your own folder. Shared records, enums and ports live in `domain/` and `ports/` and change only through the integrator.
* Tests that need a real Docker daemon are marked `@pytest.mark.docker` and skip automatically when there is none. Cloud sessions have no Docker daemon.
* Tests run offline. A test that opens a network connection fails.
* Assert on records and tool-call paths, never on model prose.

## Checks
`make check` runs ruff, pyright, import-linter, pytest (unit, workflow, asks) and the secret scan. It must pass before you ask for review and before anyone merges.

## Progress
* `STATUS.md` is edited only by the integrator (otherwise every PR conflicts on it). Builders report state through the PR: open it as a draft while building, mark it ready for review when done, and use labels `needs-owner-look` or `needs-owner` when blocked.
* PR title: `WPnn: <package name>`. PR body: what you built, acceptance tests passing, asks covered, anything you changed outside your folders and why.
* After three failed review rounds on the same package, add `needs-owner-look` to the PR. Keep working unless the owner says stop.

## Reviews and merging
Every session uses the same GitHub account, so GitHub approvals are impossible. Reviewers post their verdict as a PR comment whose first line is exactly one of: `SPEC APPROVED`, `CODE APPROVED`, `SPEC CHANGES REQUESTED`, `CODE CHANGES REQUESTED`, followed by the numbered list. A verdict applies to the commit that was the PR head when it was posted; a new push needs a new verdict.

See `docs/process/team/process.md` and `docs/process/build-decisions.md`. Short version: merge only when spec review and code review pass, `make check` passes on a branch rebased on main, and you hold the merge lock. If anything breaks, do not merge and do not revert: label the PR `needs-owner`, write what broke and the options, and wait.

## Shared-file conflicts on merge (owner rule, 3 Dec, D29)
A `docs/asks.yaml` rebase conflict where both sides only added entries is resolved by keeping both; verdicts carry over and `make check` must pass. Every other shared-file conflict holds for the owner (merge-with-lock skill).
