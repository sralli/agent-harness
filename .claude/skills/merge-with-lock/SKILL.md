---
name: merge-with-lock
description: Merge an approved PR into main safely, one at a time, and hold for the owner if anything breaks. Use only after spec review and code review both approved.
---

# Merge with lock

1. Confirm the PR has a `SPEC APPROVED` comment and a `CODE APPROVED` comment, both posted after the current head commit was pushed.
2. Take the lock. All sessions share one GitHub account, so assignment cannot tell sessions apart: instead comment `LOCK WPnn` on the `merge lock` issue (#1), then read the issue's comments. You hold the lock if the newest `LOCK`/`UNLOCK` comment is your `LOCK WPnn`. If another package holds it, wait 3 minutes and retry. A `LOCK` older than 30 minutes with no `UNLOCK` and no `needs-owner` label on that PR may be treated as stale.
3. `git fetch origin && git rebase origin/main` on the PR branch. If the rebase conflicts outside the package's own folders, go to HOLD, with one exception (owner rule, 3 Dec, decision D29):
   - **`docs/asks.yaml`, both sides only added entries:** resolve by keeping both sides' entries (no entry removed or changed), commit, push. The existing SPEC and CODE verdicts carry over for this conflict-only change; say so in a PR comment listing the kept entries. `make check` in step 4 must still pass.
   - Any other shared-file conflict, or an asks.yaml conflict where an entry was changed or removed: HOLD.
4. Run `make check`. If it fails, go to HOLD.
5. `gh pr merge <pr> --squash --delete-branch`.
6. On main: `git pull && make check`. If it fails, go to HOLD (do not revert).
7. Release the lock: comment `UNLOCK WPnn` on issue #1. (The integrator updates STATUS.md.)

## HOLD
Do not merge anything else and do not revert anything.
1. `gh pr edit <pr> --add-label needs-owner`.
2. Comment on the PR: what broke (command and error), the likely cause, and two or three options with your recommendation.
3. Do not post `UNLOCK`, so nobody else merges onto a broken state.
4. Wait for the owner's reply on the PR.
