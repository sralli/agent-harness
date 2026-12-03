# Status

Edited only by the integrator, from PR state. Last checked 2026-12-03 11:45 UTC.

- **Merged:** WP00 spine (PR #2), WP04 tool door (PR #4, 11:41).
- **In review:** WP07 (#6) has both approvals and is next to merge. Spec approved, code changes requested: WP01, WP02, WP03, WP09, WP11. Changes requested on both sides: WP05, WP06, WP08, WP10. INT #14, #15 await code review.
- **Blocked:** WP05 (#8) also needs the owner to run its Docker suite before merge. WP08 (#9) is on its third round of spec changes requested; next failure means `needs-owner-look`.

**Wave 2 ready to start (all dependencies merged):** none yet.

| Wave-2 package | Depends on | Still waiting on |
|---|---|---|
| WP12 | WP03, WP04, WP05, WP09, WP10 | WP03, WP05, WP09, WP10 |
| WP13 | WP03, WP09 | all |
| WP14 | WP04, WP10 | WP10 |
| WP15 | WP12 | all |
| WP16 | WP03, WP06, WP08 | all |
| WP17 | WP16, WP10 | all |
| WP18 | WP03, WP06, WP08 | all |
| WP19 | WP18, WP10, WP14 | all |
| WP20 | WP03, WP06 | all |
| WP21 | WP10, WP12, WP14, WP05 | WP05, WP10, WP12, WP14 |
| WP22 | WP09, WP16, WP18 | all |
| WP23 | WP02, WP11 | all |

## Cross-package issues (integrator watching)

1. ~~WP11 and WP01/WP02 endpoint mismatch~~: resolved. WP11 (#12) now mirrors WP02's `POST /agui` and resume shape; spec approved 11:33.
2. **WP08 fixture layout vs WP07.** WP08 reads its own test world in a layout documented in `adapters/tools/world.py`; WP07's `backend/fixtures/` must match it, or `world.py` must change, before WP08 switches to the real fixtures.
3. **`docs/asks.yaml`**: nearly every wave-1 PR edits it, so expect rebase conflicts there at merge time. Resolve by keeping both sides' entries.
5. **`make check` frontend step** fails in fresh cloud sessions only because frontend deps are not installed. Run `cd frontend && npm ci` once; then `make check` passes in full on main.
4. **WP01 (#10) edits WP00's `backend/tests/unit/test_migration.py`** (drops the "no `users` table" assertion that migration 0101 contradicts). Acceptable as part of WP01; noted for the code reviewer.

## Shared-file requests (integrator queue)

| From | Request | Plan |
|---|---|---|
| WP09 #5 | `MissingApiKey`, `UnsafeRecording` in `domain/errors.py` | [INT PR #14](https://github.com/sralli/agent-harness/pull/14), awaiting code review |
| WP01 #10, WP02 #11 | `httpx` as a pinned dev dependency (tests import it); `sqlalchemy` is already pulled in by `fastapi-users[sqlalchemy]` | [INT PR #15](https://github.com/sralli/agent-harness/pull/15), awaiting code review |
| WP04 #4 | `SourceStore` port in `ports/` | WP04 merged. Will promote `core/gateway/handlers.SourceSink` together with WP10's `EvidenceStore` (which also stores sources) once WP10 merges, so there is one port, not two. |
| WP04 #4 | `ToolOutcome.partial` value? | Not made. The enum is fixed in `docs/architecture.md` §58 and WP04's `timeout` + `partial:` error fits it. Owner decides if a distinct value is wanted (would need an architecture PR with `needs-owner`). |
| WP08 #9 | `ToolBackend` Protocol in `ports/` | after WP04 and WP08 merge |
| WP10 #7 | Promote `EvidenceStore` to `ports/`; Postgres adapter; `adapters/postgres.py` vs `adapters/postgres/` package clash | after WP10 merges |
| WP05 #8 | Replace spine `adapters/subprocess_sandbox.py` with re-export; sandbox image build in `docker-compose.yml` | after WP05 merges |
| WP11 #12 | `frontend/package.json` test script run by `make frontend-check`; `/` redirect to `/chat` | after WP11 merges |
| WP01, WP02, WP03, WP04 (merged), WP05, WP09 | Composition-root wiring in `api/wiring.py` (Auth + `HARNESS_JWT_SECRET`, AguiService, PluginSkills, Gateway, sandbox, model switch) | one INT PR per package, after each merges |

| Package | Wave | Reviewer | Status | Session | Branch / PR | Blocker | Next |
|---|---|---|---|---|---|---|---|
| WP00 Spine | 0 | Owner + code reviewer | merged | | wp/00-spine / [PR #2](https://github.com/sralli/agent-harness/pull/2) | Docker daemon missing here: fallback used, see PR | Owner approval, then wave 1 |
| WP01 Login and ownership | 1 | SR1 | in review | | wp/01-login-and-ownership / [PR #10](https://github.com/sralli/agent-harness/pull/10) | | Code changes requested 11:39; builder fixes |
| WP02 AG-UI endpoint and sessions | 1 | SR1 | in review | | wp/02-agui-endpoint / [PR #11](https://github.com/sralli/agent-harness/pull/11) | | Code changes requested 11:39; builder fixes |
| WP03 Agents and skills runtime | 1 | SR2 | in review | | wp/03-agents-skills-runtime / [PR #13](https://github.com/sralli/agent-harness/pull/13) | | Spec approved; code changes requested 11:39 |
| WP04 Tool door | 1 | SR3 | merged | | wp/04-tool-door / [PR #4](https://github.com/sralli/agent-harness/pull/4) | | Done. Integrator: wiring + SourceStore port |
| WP05 Code sandbox | 1 | SR2 | changes requested | | wp/05-code-sandbox / [PR #8](https://github.com/sralli/agent-harness/pull/8) | Owner must run Docker suite | Spec and code changes requested; builder fixes |
| WP06 SDK generator and tool schemas | 1 | SR2 | in review | | wp/06-sdk-generator / [PR #3](https://github.com/sralli/agent-harness/pull/3) | | Fixed in bf29b61; spec and code re-review |
| WP07 The synthetic world | 1 | SR4 | in review | | wp/07-synthetic-world / [PR #6](https://github.com/sralli/agent-harness/pull/6) | | Spec + code approved on d861b66; merge with lock |
| WP08 Fixture tools and mock firm | 1 | SR4 | changes requested | | wp/08-fixture-tools / [PR #9](https://github.com/sralli/agent-harness/pull/9) | Third spec round failed; fixture layout vs WP07 | Builder fixes; next fail adds needs-owner-look |
| WP09 Model switch | 1 | SR4 | in review | | wp/09-model-switch / [PR #5](https://github.com/sralli/agent-harness/pull/5) | | Spec approved; fixed code items in b26b3e3; code re-review |
| WP10 Artifacts and evidence store | 1 | SR5 | changes requested | | wp/10-artifacts-evidence / [PR #7](https://github.com/sralli/agent-harness/pull/7) | | Spec and code changes requested; builder fixes |
| WP11 Chat UI | 1 | SR1 | in review | | wp/11-chat-ui / [PR #12](https://github.com/sralli/agent-harness/pull/12) | | Spec approved; code changes requested 11:39 |
| WP12 Parent loop and phases | 2 | SR5 | todo | | | | |
| WP13 Router and routing eval | 2 | SR5 | todo | | | | |
| WP14 Approvals and send-once | 2 | SR3 | todo | | | | |
| WP15 Sub-agent checks | 2 | SR5 | todo | | | | |
| WP16 Research skills A | 2 | SR6 | todo | | | | |
| WP17 Research skills B and agent | 2 | SR6 | todo | | | | |
| WP18 Patent skills A | 2 | SR6 | todo | | | | |
| WP19 Patent skills B and agent | 2 | SR6 | todo | | | | |
| WP20 Shared skills | 2 | SR6 | todo | | | | |
| WP21 Change tracker and restart recovery | 2 | SR3 | todo | | | | |
| WP22 Fake model rules | 2 | SR4 | todo | | | | |
| WP23 Live tracker | 2 | SR1 | todo | | | | |
| WP24 Adversarial and end-to-end tests | 3 | SR5 | todo | | | | |
| WP25 Demo, README and recording | 3 | SR6 | todo | | | | |
