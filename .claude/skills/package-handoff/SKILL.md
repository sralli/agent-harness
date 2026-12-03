---
name: package-handoff
description: Open a package PR in the standard format and update STATUS.md. Use when a builder has finished a package or a round of fixes.
---

# Package handoff

1. `make check` passes locally.
2. PR title `WPnn: <package name>`. Body:
   - What was built (3 to 6 bullets)
   - Acceptance tests: each one from the package file, with the test name, all passing
   - Brief asks covered: ids, with the test file for each
   - Shared-file changes requested (never made directly), with the reason
   - Anything left out, and why
3. Request review from the spec reviewer for this package (see docs/team/process.md) and the code reviewer.
4. Update the package row in STATUS.md: status `in review`, PR link, next step.
5. After a review asking for changes: fix, push, reply to each numbered item with the commit that fixes it. On the third round of requested changes, add the label `needs-owner-look` and a note in STATUS.md, then keep going.
