# Status

Edited only by the integrator, from PR state. Last checked 2026-12-03 18:58 UTC.

- **Merged:** wave 1 complete: WP00-WP11 (WP05 landed 18:23 per D31). Wave 2: WP13, WP14, WP16, WP17, WP18, WP19, WP20, WP22, WP23 (9 of 12). INT #14, #15, #16, #22, #23, #25, #28, #30, #31, #32, #33.
- **In review:** WP12 (#35): spec + code approved on 144023c at 18:47; its spec reviewer merges next. INT #36 and #37 merged.
- **Blocked:** none. WP15 and WP21 become ready when WP12 merges. Issue #34 (sandbox hardening): the owner's macOS run with Docker passes all Docker contract cases (571 passed, per INT #37); `docker compose build sandbox` (INT #36) still unbuilt.

**Wave 2 ready to start (all dependencies merged, not yet opened):** none. WP12 open (#35); WP15 and WP21 follow WP12. Wave 3 (WP24, WP25) starts when wave 2 is merged.

| Wave-2 package | Depends on | Still waiting on |
|---|---|---|
| WP12 | WP03, WP04, WP05, WP09, WP10 | **ready** (PR #35 open) |
| WP13 | WP03, WP09 | merged |
| WP14 | WP04, WP10 | merged |
| WP15 | WP12 | WP12 |
| WP16 | WP03, WP06, WP08 | merged |
| WP17 | WP16, WP10 | merged |
| WP18 | WP03, WP06, WP08 | merged |
| WP19 | WP18, WP10, WP14 | merged |
| WP20 | WP03, WP06 | merged |
| WP21 | WP10, WP12, WP14, WP05 | WP12 |
| WP22 | WP09, WP16, WP18 | merged |
| WP23 | WP02, WP11 | merged |

## Cross-package issues (integrator watching)

1. ~~WP11 and WP01/WP02 endpoint mismatch~~: resolved. WP11 (#12) now mirrors WP02's `POST /agui` and resume shape; spec approved 11:33.
2. **WP08 fixture layout vs WP07**: both merged. Check whether WP08's `adapters/tools/world.py` reads `backend/fixtures/` (WP07) or still only its test world; if not, WP16/WP18 builders will hit it first.
3. ~~`docs/asks.yaml` conflicts halting merges~~: resolved by owner decision D29 (keep both sides of append-only conflicts; verdicts carry over). Merges resumed 12:19.
5. **`make check` frontend step** fails in fresh cloud sessions only because frontend deps are not installed. Run `cd frontend && npm ci` once; then `make check` passes in full on main.
4. **WP01 (#10) edits WP00's `backend/tests/unit/test_migration.py`** (drops the "no `users` table" assertion that migration 0101 contradicts). Acceptable as part of WP01; noted for the code reviewer.
7. ~~No FastAPI app~~: resolved by INT #33. `docs/architecture.md` puts the FastAPI app in `api/`, but no package file owns assembling it, and nothing calls `FastAPI(...)`. WP01's auth routes and WP02's `/agui` and history routes are built but not served. The `/agui` service needs WP12's root graph. [INT PR #33](https://github.com/sralli/agent-harness/pull/33) adds `api/app.py` (`create_app`, run with `uvicorn --factory harness.api.app:create_app_from_env`): auth + history routes; `HARNESS_JWT_SECRET` and `HARNESS_DATABASE_URL` required (users live in Postgres, so no in-memory mode). `/agui` is mounted once WP12 lands. Merged 16:04.
6. **Another session is editing `STATUS.md`** (commits `bf57f91` 14:43 and `b139042` 15:06, both by the session that merged INT #22 and #28, with "Last checked" times 20-35 minutes in the future). AGENTS.md makes `STATUS.md` integrator-only; the integrator rebuilds on top of these edits.

## Shared-file requests (integrator queue)

| From | Request | Plan |
|---|---|---|
| WP09 #5 | `MissingApiKey`, `UnsafeRecording` in `domain/errors.py` | [INT PR #14](https://github.com/sralli/agent-harness/pull/14), merged 14:35 |
| WP01 #10, WP02 #11 | `httpx` as a pinned dev dependency (tests import it); `sqlalchemy` is already pulled in by `fastapi-users[sqlalchemy]` | [INT PR #15](https://github.com/sralli/agent-harness/pull/15), merged 14:33 |
| (integrator) | Move the frontend test loader (`register.mjs`, `resolve.mjs`) out of WP11's folder to `frontend/test/` (code reviewer suggestion on #23) | [INT PR #32](https://github.com/sralli/agent-harness/pull/32), merged 16:02 |
| WP04 #4, WP08 #9 | `ToolBackend` port; real `Gateway` over WP08 fixture tools in `api/wiring.py` (+ `EventingToolPort` for `artifact.saved`) | [INT PR #16](https://github.com/sralli/agent-harness/pull/16), merged 14:38. The real `Gateway` is now wired; `StubGateway` remains only for older tests. Open points for the reviewer: 200-call budget placeholder; `artifact.saved` is also emitted when a repeated call key is answered from the log. |
| WP04 #4 | `SourceStore` port in `ports/` | WP04 merged. Will promote `core/gateway/handlers.SourceSink` together with WP10's `EvidenceStore` (which also stores sources) once WP10 merges, so there is one port, not two. |
| WP04 #4 | `ToolOutcome.partial` value? | Not made. The enum is fixed in `docs/architecture.md` §58 and WP04's `timeout` + `partial:` error fits it. Owner decides if a distinct value is wanted (would need an architecture PR with `needs-owner`). |
| WP10 #7 | Promote `EvidenceStore` to `ports/`; Postgres adapter; `adapters/postgres.py` vs `adapters/postgres/` package clash | [INT PR #28](https://github.com/sralli/agent-harness/pull/28) (with WP04's `SourceStore`; `MemorySourceSink` removed; `PgEvidenceStore` in `adapters/postgres.py`): merged 15:03, with integrator migration `1002_int_sources_per_user.sql` (sources keyed `(user_id, source_id)`). `docs/architecture.md` says one migration file per package; this one is an integrator schema fix. |
| WP05 #8 | Sandbox image build in `docker-compose.yml` | [INT PR #36](https://github.com/sralli/agent-harness/pull/36), merged 18:51 (not built here: no Docker daemon; add to issue #34) |
| WP05 #8 | Replace spine `adapters/subprocess_sandbox.py` with a re-export; wire `RecordingSandbox(DockerSandbox \| SubprocessSandbox)` | with the WP12 wiring PR (both change `api/wiring.py`) |
| WP12 #35 | Wire `ParentLoop` (AsyncPostgresSaver, `setup()` at boot) in place of `ThinPath` in `api/wiring.py` and `demo.py`; remove `ThinPath`, `CheckpointStore`/`CheckpointRecord`, Pg/Memory checkpoint stores and drop `run_checkpoints`; mount `/agui` in `api/app.py` | after WP12 merges |
| WP11 #12 | `/` redirects to `/chat` | WP11 merged: INT PR next |
| Orchestrator, for WP20 #17 | `FakeModel(preferred_skill=...)`; wiring passes `demo-echo` | [INT PR #22](https://github.com/sralli/agent-harness/pull/22) (opened by the orchestrator): merged 14:43 after code re-review of 963ad46. Touches `api/wiring.py`, as does #16: whichever merges second rebases. |
| WP20 #17 | `partial: true` entries in `docs/asks.yaml` for R33, R38, R48 | Builder adds them (AGENTS.md: builders edit asks.yaml for their own tests). |
| WP13 #20 | `Makefile` target `eval-routing` | [INT PR #25](https://github.com/sralli/agent-harness/pull/25), merged 14:36 |
| WP13 #20 | Optional `question` field on `RouteDecision` (replaces `"clarify"` sentinel) | Deferred: optional, and it changes the route model output shape used by WP13's router, WP22's fake `route` rule and any model recordings. Revisit with WP12 or the owner. |
| WP11 #12, WP23 #18 | `frontend/package.json` `test` script run by `make frontend-check` | [INT PR #23](https://github.com/sralli/agent-harness/pull/23), merged 14:37 (36 frontend tests now in `make check`) |
| WP23 #18 | Mount `<Tracker>` beside the chat page; `TrackerSource` adapter on `ChatController` events | [INT PR #30](https://github.com/sralli/agent-harness/pull/30), merged 15:46 (42/42 frontend tests). Follow-up: WP11's `sse.ts` drops `TOOL_CALL_*` events, so live SDK calls reach the tracker only via history. |
| WP23 #18 | `GET /runs/{id}/history` also returns `tool_calls`, `artifacts`, `mode`, `recovery` | [INT PR #31](https://github.com/sralli/agent-harness/pull/31), merged 15:44. `title`/`claims` left out until artifacts store them. Additive; fits architecture §10 ("full history"). `mode` returns Unknown (stored only per model call), `recovery` waits on WP21, artifact `title`/`claims` are Unknown (not stored), artifact `content` is a string where the tracker expects a field map (design gap, non-blocking). |
| WP16 #19, WP18 #21 | Skills take no arguments, so each re-runs its searches instead of taking the previous skill's artifact | Design question on the skill invocation contract (architecture): owner decides. Not started. |
| WP01, WP02, WP03, WP04 (done in #16), WP05, WP09 | Composition-root wiring (note: WP02's `build_router` is not mounted in `api/wiring.py` yet) in `api/wiring.py` (Auth + `HARNESS_JWT_SECRET`, AguiService, PluginSkills, Gateway, sandbox, model switch) | one INT PR per package, after each merges |

| Package | Wave | Reviewer | Status | Session | Branch / PR | Blocker | Next |
|---|---|---|---|---|---|---|---|
| WP00 Spine | 0 | Owner + code reviewer | merged | | wp/00-spine / [PR #2](https://github.com/sralli/agent-harness/pull/2) | Docker daemon missing here: fallback used, see PR | Owner approval, then wave 1 |
| WP01 Login and ownership | 1 | SR1 | merged | | wp/01-login-and-ownership / [PR #10](https://github.com/sralli/agent-harness/pull/10) | | Done. Integrator: wiring (Auth, HARNESS_JWT_SECRET) |
| WP02 AG-UI endpoint and sessions | 1 | SR1 | merged | | wp/02-agui-endpoint / [PR #11](https://github.com/sralli/agent-harness/pull/11) | | Done. Integrator: wire AguiService |
| WP03 Agents and skills runtime | 1 | SR2 | merged | | wp/03-agents-skills-runtime / [PR #13](https://github.com/sralli/agent-harness/pull/13) | | Done. Integrator: wire PluginSkills |
| WP04 Tool door | 1 | SR3 | merged | | wp/04-tool-door / [PR #4](https://github.com/sralli/agent-harness/pull/4) | | Done. Integrator: wiring + SourceStore port |
| WP05 Code sandbox | 1 | SR2 | merged | | wp/05-code-sandbox / [PR #8](https://github.com/sralli/agent-harness/pull/8) | | Done (D31). Integrator: sandbox wiring, compose entry |
| WP06 SDK generator and tool schemas | 1 | SR2 | merged | | wp/06-sdk-generator / [PR #3](https://github.com/sralli/agent-harness/pull/3) | | Done |
| WP07 The synthetic world | 1 | SR4 | merged | | wp/07-synthetic-world / [PR #6](https://github.com/sralli/agent-harness/pull/6) | | Done |
| WP08 Fixture tools and mock firm | 1 | SR4 | merged | | wp/08-fixture-tools / [PR #9](https://github.com/sralli/agent-harness/pull/9) | | Done. Integrator: ToolBackend port, wire handlers into Gateway |
| WP09 Model switch | 1 | SR4 | merged | | wp/09-model-switch / [PR #5](https://github.com/sralli/agent-harness/pull/5) | | Done. Integrator: wiring for model modes |
| WP10 Artifacts and evidence store | 1 | SR5 | merged | | wp/10-artifacts-evidence / [PR #7](https://github.com/sralli/agent-harness/pull/7) | | Done. Integrator: EvidenceStore + SourceStore ports, Pg adapter |
| WP11 Chat UI | 1 | SR1 | merged | | wp/11-chat-ui / [PR #12](https://github.com/sralli/agent-harness/pull/12) | | Done. Integrator: frontend test script, `/` redirect |
| WP12 Parent loop and phases | 2 | SR5 | in review | | wp/12-parent-loop / [PR #35](https://github.com/sralli/agent-harness/pull/35) | | Spec + code approved on 144023c; merge with lock. Then integrator: ParentLoop wiring PR |
| WP13 Router and routing eval | 2 | SR5 | merged | | wp/13-router-eval / [PR #20](https://github.com/sralli/agent-harness/pull/20) | | Done. Integrator: `eval-routing` Makefile target |
| WP14 Approvals and send-once | 2 | SR3 | merged | | wp/14-approvals-send-once / [PR #27](https://github.com/sralli/agent-harness/pull/27) | | Done |
| WP15 Sub-agent checks | 2 | SR5 | todo | | | | |
| WP16 Research skills A | 2 | SR6 | merged | | wp/16-research-skills-a / [PR #19](https://github.com/sralli/agent-harness/pull/19) | | Done |
| WP17 Research skills B and agent | 2 | SR6 | merged | | wp/17-research-skills-b-and-agent / [PR #26](https://github.com/sralli/agent-harness/pull/26) | | Done |
| WP18 Patent skills A | 2 | SR6 | merged | | wp/18-patent-skills-a / [PR #21](https://github.com/sralli/agent-harness/pull/21) | | Done |
| WP19 Patent skills B and agent | 2 | SR6 | merged | | wp/19-patent-skills-b / [PR #29](https://github.com/sralli/agent-harness/pull/29) | | Done |
| WP20 Shared skills | 2 | SR6 | merged | | wp/20-shared-skills / [PR #17](https://github.com/sralli/agent-harness/pull/17) | | Done |
| WP21 Change tracker and restart recovery | 2 | SR3 | todo | | | | |
| WP22 Fake model rules | 2 | SR4 | merged | | wp/22-fake-model-rules / [PR #24](https://github.com/sralli/agent-harness/pull/24) | | Done |
| WP23 Live tracker | 2 | SR1 | merged | | wp/23-live-tracker / [PR #18](https://github.com/sralli/agent-harness/pull/18) | | Done. Integrator: mount Tracker; history fields (check architecture) |
| WP24 Adversarial and end-to-end tests | 3 | SR5 | todo | | | | |
| WP25 Demo, README and recording | 3 | SR6 | todo | | | | |
