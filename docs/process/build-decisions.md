# Build decisions

How the repo was built: team shape, review and merge rules, and how I handled limits. These keep their D-numbers so links from the commit history still resolve. Product, design, runtime and safety decisions are in [docs/decisions.md](../decisions.md). The story of the build is in [docs/process/README.md](README.md).

| ID | Date | Decision | Chosen | Why |
|---|---|---|---|---|
| D11 | 3 Dec | Builder | Claude Code | Brief encourages AI coding tools |
| D24 | 3 Dec | Build team | Cloud sessions: 12 builders, 6 spec reviewers, 1 code reviewer, 1 integrator; spine first | Parallel work on a shared contract |
| D25 | 3 Dec | Merging | Reviewers merge when checks pass; if anything breaks, hold and ask the owner | Fast normally, a person decides when it breaks |
| D27 | 3 Dec | Review verdicts and merge lock | Verdict comments plus a comment lock on issue #1 | One shared GitHub account cannot approve its own PRs or tell sessions apart |
| D28 | 3 Dec | Docker tests for the sandbox | WP05 merges only after the owner posts a Docker test run | Cloud sessions have no Docker daemon |
| D29 | 3 Dec | asks.yaml merge conflicts | Keep both sides when packages only add entries; verdicts carry over; other shared-file conflicts hold | Append-only conflicts are routine; make check still guards the merge |
| D30 | 3 Dec | Agent count after the usage limit | Run only sessions with live work; no review subagents | 17 sessions plus subagents hit the 5-hour limit and stopped everything |
