# How the team works

## Roles

| Role | Count | Model | Does |
|---|---|---|---|
| Spine builder | 1 | Sonnet 5.5 | Builds WP00 alone, before anyone else starts. Owner approves it. |
| Builder | up to 12 at once | Sonnet 5.5 | One package each, on branch `wp/NN-name`. |
| Spec reviewer | 6 | Opus 5.5 | Checks a PR against its package file, `docs/brief.md` and `docs/asks.yaml`. Merges. |
| Code reviewer | 1 | Opus 5.5 | Checks every PR for SOLID, layer rules, typing, tests and secrets. |
| Integrator | 1 | Opus 5.5 | Owns shared files, the migration order and `STATUS.md`; prepares conflict fixes. |

Everyone runs as a Claude Code cloud session on this repo.

## Waves

| Wave | Packages | Starts when |
|---|---|---|
| 0 | WP00 spine | now |
| 1 | WP01 to WP11 | owner approves WP00 |
| 2 | WP12 to WP23 | the packages each one depends on are merged (see each package file) |
| 3 | WP24, WP25 | wave 2 merged |

A builder may start a wave-2 package early against the ports, as long as its dependencies' interfaces exist in main.

## Spec reviewer groups

| Reviewer | Packages |
|---|---|
| SR1 Door and screens | WP01, WP02, WP11, WP23 |
| SR2 Plugins, sandbox, SDK | WP03, WP05, WP06 |
| SR3 Safety | WP04, WP14, WP21 |
| SR4 World, tools, models | WP07, WP08, WP09, WP22 |
| SR5 State, loop, routing, tests | WP10, WP12, WP13, WP15, WP24 |
| SR6 Skills and demo | WP16, WP17, WP18, WP19, WP20, WP25 |

## Life of a package
1. Builder opens a draft PR (`WPnn: name`) early, writes the acceptance tests from the package file, then the code.
2. Builder runs `make check` and marks the PR ready for review.
3. Spec reviewer and code reviewer review in parallel. Each posts one verdict comment (first line `SPEC APPROVED`, `CODE APPROVED`, `SPEC CHANGES REQUESTED` or `CODE CHANGES REQUESTED`) for the current head commit.
4. Builder fixes and pushes. Repeat. After three rounds of requested changes, the builder adds `needs-owner-look` and keeps going.
5. When both approval comments exist for the current head commit, the spec reviewer merges (below).

## Merging
1. Take the merge lock: comment `LOCK WPnn` on issue #1 (`merge lock`) and follow `.claude/skills/merge-with-lock`. If another package holds it, wait.
2. Rebase the branch on main. Run `make check`.
3. If it passes, squash-merge, then run `make check` on main.
4. Release the lock: comment `UNLOCK WPnn` on issue #1. The integrator updates `STATUS.md`.

**If anything breaks** (a rebase conflict you cannot resolve inside the package's folders, `make check` failing before or after the merge, or a change needed in a shared file): stop. Do not merge further and do not revert. Add the `needs-owner` label to the PR, comment with what broke, the likely cause and the options, keep the lock, and wait for the owner.

## Progress tracking
* `STATUS.md` has one row per package: owner session, status, branch, PR, blocker, next step. Only the integrator edits it, from PR state.
* Statuses: `todo`, `building`, `in review`, `changes requested`, `needs-owner`, `merged`.
* `make coverage` prints, for each brief ask in `docs/asks.yaml`, its tests and whether they pass. That is the single view of how close we are.
