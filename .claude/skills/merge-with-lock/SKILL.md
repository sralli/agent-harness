---
name: merge-with-lock
description: Merge an approved PR into main safely, one at a time, and hold for the owner if anything breaks. Use only after spec review and code review both approved.
---

# Merge with lock

1. Confirm both reviews are approvals on the latest commit.
2. Take the lock: `gh issue list --search "merge lock in:title" --state open` to find it, then `gh issue edit <n> --add-assignee @me`. If someone else is assigned, wait and retry later. Never remove another agent's assignment.
3. `git fetch origin && git rebase origin/main` on the PR branch. If the rebase conflicts outside the package's own folders, go to HOLD.
4. Run `make check`. If it fails, go to HOLD.
5. `gh pr merge <pr> --squash --delete-branch`.
6. On main: `git pull && make check`. If it fails, go to HOLD (do not revert).
7. Release the lock: `gh issue edit <n> --remove-assignee @me`. Set the package row in STATUS.md to `merged`.

## HOLD
Do not merge anything else and do not revert anything.
1. `gh pr edit <pr> --add-label needs-owner`.
2. Comment on the PR: what broke (command and error), the likely cause, and two or three options with your recommendation.
3. Keep the lock assigned so nobody else merges onto a broken state.
4. Set the STATUS.md row to `needs-owner`, then wait for the owner's reply on the PR.
