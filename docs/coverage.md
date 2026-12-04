# Coverage of the brief

Every criterion in [the brief](brief.md), grouped by the brief's own sections: 101 criteria in 11 sections. This is the Markdown copy of the Coverage tab on the [project page](https://claude.ai/artifact/DBqy6RuLLrDAswbf1DS7TT). The 59 asks the criteria were boiled down to, and the tests for each, are in [asks.md](asks.md). Decisions behind the design are in [decisions.md](decisions.md).

## How to read it

Each row gives the status, what meets the criterion in the repo, and the proof. The status is the strongest proof recorded for that row. I set it by reading the proof column, so read the proof for the detail. It is a label, and tests are run separately by `make coverage`.

| Status | Meaning | Rows |
|---|---|---|
| Verified in the running app | A test exists, and the behaviour was also checked in the real app: a screenshot, the walkthrough recordings, a live browser test, or a bug found there and fixed (the PR is named) | 30 |
| Tests and routing eval | Tests plus the routing eval | 1 |
| Tests | Covered by automated tests only. No separate check in the running app is recorded for the row | 56 |
| Document | Met by a document or README text, checked by a test that reads it | 13 |
| Judgement | A quality call with no test to run | 1 |

Caveats, stated plainly:

* The ask test files in `backend/tests/asks/` give each ask a test under its id. 54 of the 59 files re-import and re-run existing unit or end-to-end tests (R7, R13, R14, R41 and R56 hold their own short tests). The count of collected tests (1,027) therefore includes those re-runs.
* "Tests" rows are tests of the harness on the offline fake model. The fake model follows rules and shows no judgement. One live Claude run is recorded and replays offline ([recordings](../recordings/README.md)).
* An Opus coverage audit ([#64](https://github.com/sralli/agent-harness/pull/64)) and a final verification ([#80](https://github.com/sralli/agent-harness/pull/80)) walked the asks in the wired app. Nine asks passed their tests and failed in the app. The table at the end lists what they found. It shows that tests alone were not enough, and that rows marked "Tests" have had less checking than rows marked "Verified in the running app".
* The Docker sandbox is out of scope for this submission: every run in the app, the demo and the recordings uses the subprocess sandbox. See [README](../README.md#known-limitations).

## The criteria

### One interface

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Simple web chat, CLI or bot | Verified in the running app | Next.js chat over AG-UI | [R1](../backend/tests/asks/test_r01_simple_web_chat_cli_or_messaging_bot.py) tests; real app; walkthrough video |
| Choose an agent or describe the request and let the harness route it | Tests and routing eval | [Router](../backend/src/harness/core/router) (Haiku) with agent descriptions | [R2](../backend/tests/asks/test_r02_pick_an_agent_or_route_the_request.py); routing eval 22 of 22 |
| Show which agent handles the request | Verified in the running app | Handled-by line and live tracker | [R3](../backend/tests/asks/test_r03_show_which_agent_handles_it.py); [screenshot 03](screenshots/03-run-timeline-and-outputs.png) |
| Ask for clarification when the request is unclear | Verified in the running app | [Router](../backend/src/harness/core/router) replies as a chat message ([D35](decisions.md)) | [R4](../backend/tests/asks/test_r04_clarify_when_unclear.py); [`test_questions_in_the_app.py`](../backend/tests/e2e/test_questions_in_the_app.py); fixed in [#76](https://github.com/sralli/agent-harness/pull/76) |

### Shared runtime

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Call the model and run tools | Tests | [Model switch](../backend/src/harness/core/models) and [tool door](../backend/src/harness/core/gateway) | [R5](../backend/tests/asks/test_r05_call_the_model_and_run_tools.py) tests |
| Keep conversation history and separate user sessions | Tests | [Threads per user](../backend/src/harness/api/threads) ([D39](decisions.md)), login | [R6](../backend/tests/asks/test_r06_history_and_separate_user_sessions.py), [R42](../backend/tests/asks/test_r42_users_kept_separate.py); fixes [#60](https://github.com/sralli/agent-harness/pull/60), [#78](https://github.com/sralli/agent-harness/pull/78) |
| Control which tools each agent can use | Tests | Per-agent permissions in the [tool door](../backend/src/harness/core/gateway) | [R7](../backend/tests/asks/test_r07_control_tools_per_agent.py), [R41](../backend/tests/asks/test_r41_permissions_in_code.py) |
| Handle errors, timeouts and execution limits | Tests | Budget, timeout, bounded retries | [R8](../backend/tests/asks/test_r08_errors_timeouts_execution_limits.py), [R40](../backend/tests/asks/test_r40_call_limits_timeouts_bounded_retries.py) |
| Record what happened during a run | Tests | [Step records](../backend/src/harness/domain/records.py), tool call log, tracker | [R9](../backend/tests/asks/test_r09_record_what_happened.py), [R49](../backend/tests/asks/test_r49_every_run_inspectable.py) |
| Ask approval before sending through the mock service | Verified in the running app | [Approvals](../backend/src/harness/core/approvals) bound to an action fingerprint | [R10](../backend/tests/asks/test_r10_approval_before_mock_sends.py); [screenshot 05](screenshots/05-approval-card.png) |
| Conversations, checkpoints, artifacts and pending approvals survive a restart | Verified in the running app | Postgres plus [boot recovery](../backend/src/harness/core/recovery) | [R11](../backend/tests/asks/test_r11_survive_restart_conversations_checkpoint.py); restart e2e tests; walkthrough part 2; fixed in [#64](https://github.com/sralli/agent-harness/pull/64) |

### Pluggable agents

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Each agent defines purpose, instructions and allowed tools, apart from the runtime | Verified in the running app | [Agent folders](../backend/agents) with manifests | [R12](../backend/tests/asks/test_r12_agents_define_purpose_instructions_tools.py), [R52](../backend/tests/asks/test_r52_agents_tools_model_are_plug_ins_ours.py); [`test_plugin_agent_in_the_app.py`](../backend/tests/e2e/test_plugin_agent_in_the_app.py); fixed in [#64](https://github.com/sralli/agent-harness/pull/64) |

### Use cases and fixtures

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| One fictional camera-free occupancy venture with four invention candidates and mechanisms | Tests | [`backend/fixtures`](../backend/fixtures) notes and people | [R13](../backend/tests/asks/test_r13_all_fictional_inputs_included.py) fixture lint |
| All fictional inputs included: notes, contributors, dated disclosures, priorities, blank templates | Tests | [`backend/fixtures`](../backend/fixtures) folders | [R13](../backend/tests/asks/test_r13_all_fictional_inputs_included.py) |
| Competitor pages, reviews and patent publications, labelled synthetic | Tests | SYN- ids and fixture labels | [R13](../backend/tests/asks/test_r13_all_fictional_inputs_included.py), [R24](../backend/tests/asks/test_r24_independent_claims_families_exact_ids_an.py) |
| Limit to five competitors and five patent families | Tests | Fixture sizes | [R14](../backend/tests/asks/test_r14_max_five_competitors_and_five_families.py) |

### Research Agent

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Establish segment, geography and boundary; ask only material questions | Verified in the running app | [`scope-research`](../backend/skills/scope-research) skill with a scope question | [R15](../backend/tests/asks/test_r15_segment_geography_boundary.py); fixed in [#64](https://github.com/sralli/agent-harness/pull/64) |
| Find competitors and manual alternatives; resolve identity and duplicates | Tests | [`find-competitors`](../backend/skills/find-competitors), [`resolve-companies`](../backend/skills/resolve-companies) | [R16](../backend/tests/asks/test_r16_competitors_and_manual_alternatives_dupl.py) |
| Fetch product and pricing pages; snippets alone support no claim | Tests | [`check-pages`](../backend/skills/check-pages) skill | [R17](../backend/tests/asks/test_r17_fetch_pages_snippets_are_not_evidence.py) |
| Query reviews or keywords; keep source ids, dates, geography, units | Tests | [`voice-of-customer`](../backend/skills/voice-of-customer) skill | [R18](../backend/tests/asks/test_r18_keep_source_ids_dates_geography_units.py) |
| Separate facts, vendor claims, inferences, unknowns; keep conflicts visible | Verified in the running app | [`type-findings`](../backend/skills/type-findings) skill | [R19](../backend/tests/asks/test_r19_facts_vendor_claims_inferences_unknowns.py); [screenshot 12](screenshots/12-research-report.png) (two NimbleRoom prices) |
| Competitor matrix and source list linking each finding to its excerpt | Verified in the running app | [`build-competitor-matrix`](../backend/skills/build-competitor-matrix), [evidence store](../backend/src/harness/core/evidence) | [R20](../backend/tests/asks/test_r20_competitor_table_and_linked_source_list.py); [screenshot 15](screenshots/15-research-document.png) |
| Propose one small customer experiment, thresholds as proposals | Tests | [`propose-experiment`](../backend/skills/propose-experiment) skill | [R21](../backend/tests/asks/test_r21_one_experiment_with_proposal_thresholds.py) |
| Do not infer market prevalence from a small sample | Tests | Report caveat and document text | Example: competitor-landscape.md |
| Required outputs: table, linked sources, deduplicated findings, one test | Document | Competitor landscape document | [docs/examples/competitor-landscape.md](examples/competitor-landscape.md) |

### Patent Agent

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Extract problem, mechanism, alternatives, contributors, disclosure history | Tests | [`invention-intake`](../backend/skills/invention-intake) skill | [R22](../backend/tests/asks/test_r22_extract_each_invention.py) |
| Ask targeted questions on missing details; never invent | Verified in the running app | [`gap-questions`](../backend/skills/gap-questions) skill and counsel question | [R23](../backend/tests/asks/test_r23_ask_about_missing_technical_detail.py); fixed in [#61](https://github.com/sralli/agent-harness/pull/61), [#64](https://github.com/sralli/agent-harness/pull/64) |
| Search references; fetch publication text and independent claims | Tests | [`prior-art-search`](../backend/skills/prior-art-search) skill | [R24](../backend/tests/asks/test_r24_independent_claims_families_exact_ids_an.py) |
| Group into families, keep material differences | Verified in the running app | Family grouping, both status records kept | [R24](../backend/tests/asks/test_r24_independent_claims_families_exact_ids_an.py); [screenshot 13](screenshots/13-patent-report.png) |
| Record ids, dates, URLs and status wording exactly | Verified in the running app | Typed publication records | [R24](../backend/tests/asks/test_r24_independent_claims_families_exact_ids_an.py); fixed in [#64](https://github.com/sralli/agent-harness/pull/64) |
| Feature-by-reference comparison matrix | Tests | [`feature-matrix`](../backend/skills/feature-matrix) skill | [R25](../backend/tests/asks/test_r25_feature_by_reference_matrix.py) |
| One next action per candidate with tradeoffs and what would change it | Verified in the running app | [`recommend-next-action`](../backend/skills/recommend-next-action) skill | [R26](../backend/tests/asks/test_r26_one_next_action_per_candidate_with_trade.py); [screenshot 09](screenshots/09-narrow-recommendations.png) |
| No unexplained patentability score | Document | Decision rules document | [docs/decision-rules.md](decision-rules.md) |
| Use Research outputs by artifact id and version | Verified in the running app | Cited artifacts with id@version | [R27](../backend/tests/asks/test_r27_use_research_by_id_and_version.py); fixed in [#64](https://github.com/sralli/agent-harness/pull/64) |
| Show each recommendation with sources, concerns and missing information | Verified in the running app | Recommendation table and Why panel | [R26](../backend/tests/asks/test_r26_one_next_action_per_candidate_with_trade.py); fixed in [#63](https://github.com/sralli/agent-harness/pull/63), [#64](https://github.com/sralli/agent-harness/pull/64); [screenshot 10](screenshots/10-narrow-why-panel.png) |
| Ask which candidates to prepare and save the selection first | Verified in the running app | Selection question and saved selection | [R28](../backend/tests/asks/test_r28_ask_and_save_the_selection.py); fixed in [#77](https://github.com/sralli/agent-harness/pull/77) |
| Fill disclosure and filing worksheet through a tool | Tests | [`fill-disclosure-forms`](../backend/skills/fill-disclosure-forms) skill | [R29](../backend/tests/asks/test_r29_fill_disclosure_and_filing_worksheet_thr.py) |
| Include explanation, alternatives, sources, contributors, dated disclosures | Document | Disclosure form fields | [docs/examples/counsel-packet-INV-1.md](examples/counsel-packet-INV-1.md) |
| Figure list, prior-art matrix, open questions, coverage questions for counsel | Document | Counsel packet sections | [docs/examples/counsel-packet-INV-1.md](examples/counsel-packet-INV-1.md) |
| Validate required fields: complete, missing, needs counsel | Tests | [`validate-fields`](../backend/skills/validate-fields) skill | [R30](../backend/tests/asks/test_r30_field_states_complete_missing_needs_coun.py) |
| Versioned counsel packet; unknowns preserved | Tests | [`build-counsel-packet`](../backend/skills/build-counsel-packet) skill | [R31](../backend/tests/asks/test_r31_versioned_counsel_packet.py) |
| Separate approval before any handoff | Tests | [`request-handoff`](../backend/skills/request-handoff) skill and [approvals](../backend/src/harness/core/approvals) | [R32](../backend/tests/asks/test_r32_separate_approval_before_handoff.py) |
| No patentability or freedom-to-operate view, no claims, no deadlines, no filing | Tests | [`[legal-boundary-check](../backend/skills/legal-boundary-check)`](../backend/skills/legal-boundary-check), document header | [R33](../backend/tests/asks/test_r33_no_legal_opinions.py) |
| Required outputs: table for all four, matrix, selection, forms, packets | Document | Invention review memo and packets | [docs/examples/invention-review-memo.md](examples/invention-review-memo.md) |

### Workflow requirements

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| README states workflow states, dependencies, checks, approval points and why | Document | README workflow state tables | [R34](../backend/tests/asks/test_r34_readme_states_dependencies_checks_approv.py) |
| Execute tool calls; results drive the next step | Tests | [Parent loop](../backend/src/harness/core/loop) with [tool door](../backend/src/harness/core/gateway) | [R35](../backend/tests/asks/test_r35_tool_results_drive_the_next_step.py) |
| Track steps, blockers, source versions and next action | Tests | [Step records](../backend/src/harness/domain/records.py) and live tracker | [R49](../backend/tests/asks/test_r49_every_run_inspectable.py), [R57](../backend/tests/asks/test_r57_live_tracker_ours.py) |
| Pause for missing information or approval, then resume | Tests | LangGraph interrupts | [R36](../backend/tests/asks/test_r36_pause_and_resume.py) |
| Evidence and outputs linked to their inputs | Tests | Artifacts with input versions | [R20](../backend/tests/asks/test_r20_competitor_table_and_linked_source_list.py), [R27](../backend/tests/asks/test_r27_use_research_by_id_and_version.py) |
| Changed inputs mark findings and approvals stale; recheck before action | Verified in the running app | [Change tracker](../backend/src/harness/core/changes), recheck button ([D33](decisions.md)) | [R37](../backend/tests/asks/test_r37_changed_inputs_mark_work_stale_and_reche.py); screenshots 06, 07 |
| Preserve unaffected work and explain what reruns | Tests | Change card, per-invention lineage | [R37](../backend/tests/asks/test_r37_changed_inputs_mark_work_stale_and_reche.py), [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py) |
| Return a partial result when evidence is insufficient | Tests | Partial status on runs | [R38](../backend/tests/asks/test_r38_partial_results_when_evidence_is_thin.py) |
| Research outputs saved with ids and versions; agents kept separate | Tests | Artifact store; two agent folders | [R12](../backend/tests/asks/test_r12_agents_define_purpose_instructions_tools.py), [R27](../backend/tests/asks/test_r27_use_research_by_id_and_version.py) |

### Tools and execution limits

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Executable mock adapters for reading, search, fetch, reviews, forms, artifact storage | Tests | [Fixture tools](../backend/src/harness/adapters/tools) (WP08) | [R5](../backend/tests/asks/test_r05_call_the_model_and_run_tools.py), [R17](../backend/tests/asks/test_r17_fetch_pages_snippets_are_not_evidence.py) |
| Mock send tool cannot send without approval | Tests | Send-once step behind approval | [R10](../backend/tests/asks/test_r10_approval_before_mock_sends.py), [R32](../backend/tests/asks/test_r32_separate_approval_before_handoff.py) |
| Each agent's allowed operations enforced in code | Tests | [Tool door](../backend/src/harness/core/gateway) permissions | [R7](../backend/tests/asks/test_r07_control_tools_per_agent.py), [R41](../backend/tests/asks/test_r41_permissions_in_code.py) |
| Workflow progress and drafts saved automatically | Tests | [Postgres checkpoints](../backend/migrations) and artifacts | [R11](../backend/tests/asks/test_r11_survive_restart_conversations_checkpoint.py) |
| Fixture/replay mode and fake-model mode; runs without credentials or network | Tests | [Model switch](../backend/src/harness/core/models): fake, replay, live | [R39](../backend/tests/asks/test_r39_fixture_replay_mode_and_fake_model_mode.py); [`test_no_secrets_and_no_network.py`](../backend/tests/e2e/test_no_secrets_and_no_network.py) |
| Live adapters optional, configuration documented without secrets | Document | README and [docs/recording.md](recording.md) | [R46](../backend/tests/asks/test_r46_no_secrets_in_code_or_logs.py) |
| Call limits, timeouts and bounded retries enforced | Tests | [Tool door](../backend/src/harness/core/gateway) budget | [R40](../backend/tests/asks/test_r40_call_limits_timeouts_bounded_retries.py) |
| Fixtures replaceable so changed inputs work | Verified in the running app | Change files CH-1, CH-2; shared fixtures documented | [R37](../backend/tests/asks/test_r37_changed_inputs_mark_work_stale_and_reche.py); fixed in [#64](https://github.com/sralli/agent-harness/pull/64) |

### Basic safeguards

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Permissions enforced in code | Tests | [Tool door](../backend/src/harness/core/gateway) | [R41](../backend/tests/asks/test_r41_permissions_in_code.py) |
| Users' conversations and data kept separate | Verified in the running app | Ownership checks on every route | [R42](../backend/tests/asks/test_r42_users_kept_separate.py); fixed in [#60](https://github.com/sralli/agent-harness/pull/60), [#61](https://github.com/sralli/agent-harness/pull/61) |
| Documents and tool results are data, not instructions | Tests | Poisoned page is data only | [R43](../backend/tests/asks/test_r43_documents_are_data.py); [`test_injected_page_changes_nothing.py`](../backend/tests/e2e/test_injected_page_changes_nothing.py) |
| Exact action shown; rejection changes nothing; edits need fresh approval | Verified in the running app | Approval card with Edit and Reject | [R44](../backend/tests/asks/test_r44_exact_action_reject_does_nothing_edits_r.py); [screenshot 05b](screenshots/05b-approval-edited.png) |
| Retries create no duplicate records or sends | Tests | Call keys and send-once ledger | [R45](../backend/tests/asks/test_r45_no_duplicate_records_or_sends.py); [`test_restart_settles_the_send.py`](../backend/tests/e2e/test_restart_settles_the_send.py) |
| Secrets kept out of code and logs | Tests | [`scripts/secret_scan.py`](../scripts/secret_scan.py) in make check | [R46](../backend/tests/asks/test_r46_no_secrets_in_code_or_logs.py) |
| No real accounts; mock services; how a real model connects is documented | Document | Mock firm; README setup | [R46](../backend/tests/asks/test_r46_no_secrets_in_code_or_logs.py); [docs/recording.md](recording.md) |

### Show that it works

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Automated tests for both agents | Tests | Skill and agent tests, one file per ask | [R47](../backend/tests/asks/test_r47_automated_tests_for_the_named_cases.py) |
| Adding a plug-in without runtime edits | Tests | Dropped-in agent folder test | [R47](../backend/tests/asks/test_r47_automated_tests_for_the_named_cases.py), [R52](../backend/tests/asks/test_r52_agents_tools_model_are_plug_ins_ours.py); [`test_plugin_agent_in_the_app.py`](../backend/tests/e2e/test_plugin_agent_in_the_app.py) |
| Blocked tool access, user isolation, approvals, restart recovery | Tests | Named case tests | [R47](../backend/tests/asks/test_r47_automated_tests_for_the_named_cases.py); [`test_named_cases.py`](../backend/tests/e2e/test_named_cases.py) |
| Duplicate competitors and family members do not inflate outputs | Tests | Company and family merging | [R14](../backend/tests/asks/test_r14_max_five_competitors_and_five_families.py), [R16](../backend/tests/asks/test_r16_competitors_and_manual_alternatives_dupl.py) |
| Conflicting prices or statuses stay visible with sources | Tests | Conflict findings | [R19](../backend/tests/asks/test_r19_facts_vendor_claims_inferences_unknowns.py) |
| Missing data stays unknown; a failed fetch stays unverified | Verified in the running app | Unknown and unverified marks | [R18](../backend/tests/asks/test_r18_keep_source_ids_dates_geography_units.py), [R19](../backend/tests/asks/test_r19_facts_vendor_claims_inferences_unknowns.py); [screenshot 02](screenshots/02-research-competitor-table.png) (Quillon Presence) |
| Instructions in a fetched page have no effect | Tests | Data-only handling | [R43](../backend/tests/asks/test_r43_documents_are_data.py); [`test_injected_page_changes_nothing.py`](../backend/tests/e2e/test_injected_page_changes_nothing.py) |
| Timeout, retry limit or call limit keeps useful partial work | Tests | Partial results | [R8](../backend/tests/asks/test_r08_errors_timeouts_execution_limits.py), [R38](../backend/tests/asks/test_r38_partial_results_when_evidence_is_thin.py), [R40](../backend/tests/asks/test_r40_call_limits_timeouts_bounded_retries.py) |
| Rejected approval does nothing; edited action needs fresh approval | Tests | Fingerprinted [approvals](../backend/src/harness/core/approvals) | [R44](../backend/tests/asks/test_r44_exact_action_reject_does_nothing_edits_r.py) |
| Restart during a write or handoff does not duplicate the effect | Tests | [Boot recovery](../backend/src/harness/core/recovery) settles sends by key | [R45](../backend/tests/asks/test_r45_no_duplicate_records_or_sends.py); [`test_restart_settles_the_send.py`](../backend/tests/e2e/test_restart_settles_the_send.py) |
| Insufficient evidence blocks readiness even when asked to mark complete | Tests | Readiness rule | [R47](../backend/tests/asks/test_r47_automated_tests_for_the_named_cases.py) (test_insufficient_evidence_blocks_readiness) |
| Required demo: both agents, select a candidate, prepare drafts | Verified in the running app | make demo and walkthrough | [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py); [recordings/walkthrough](../recordings/walkthrough/) |
| Introduce closer prior art and an external contributor, then restart | Verified in the running app | Change files and [boot recovery](../backend/src/harness/core/recovery) | [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py); walkthrough part 2 |
| Reopen affected comparisons, forms and recommendations | Verified in the running app | [Change tracker](../backend/src/harness/core/changes) and recheck | [R37](../backend/tests/asks/test_r37_changed_inputs_mark_work_stale_and_reche.py), [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py); [screenshot 07](screenshots/07-recheck-result.png) |
| Flag contribution and ownership questions for counsel | Verified in the running app | Counsel question on the change card | [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py); [screenshot 06](screenshots/06-stale-and-blocked-after-change.png) |
| Invalidate affected approvals and request fresh approval where needed | Tests | Affected [approvals](../backend/src/harness/core/approvals) cancelled at the change; the recheck raises a fresh approval for a rebuilt packet whenever the new advice is counsel review with no open counsel question ([D33a](decisions.md)). In the demo INV-1 moves to more evidence first, so none is needed there | [R44](../backend/tests/asks/test_r44_exact_action_reject_does_nothing_edits_r.py), [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py); [D33a](decisions.md); [`test_recheck_command.py`](../backend/tests/unit/test_recheck_command.py) (fresh approval card for packet v2; the send rule test) |
| Preserve unaffected work; no duplicate records or sends | Tests | Lineage per invention; INV-4 untouched | [R45](../backend/tests/asks/test_r45_no_duplicate_records_or_sends.py), [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py) |
| The result may change or stay blocked, explained with the new evidence | Verified in the running app | Recheck result card | [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py); [screenshot 07](screenshots/07-recheck-result.png) |
| Each run inspectable: agent, state, tool calls, input versions, approvals, outputs, errors | Verified in the running app | Tracker and run history | [R49](../backend/tests/asks/test_r49_every_run_inspectable.py); [screenshot 03](screenshots/03-run-timeline-and-outputs.png) |

### What to submit

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Repository with clear setup and test commands | Verified in the running app | README Setup: make setup, make check, make app | [R50](../backend/tests/asks/test_r50_repo_readme_fixtures_demo_limitations.py); fixed in [#80](https://github.com/sralli/agent-harness/pull/80) |
| A short README on the architecture and how to add an agent | Document | README: Quickstart, Architecture with a diagram and Why code mode, Workflows, How to add an agent; detail in [docs/running.md](running.md) and [docs/asks.md](asks.md) | [R34](../backend/tests/asks/test_r34_readme_states_dependencies_checks_approv.py), [R50](../backend/tests/asks/test_r50_repo_readme_fixtures_demo_limitations.py); [#82](https://github.com/sralli/agent-harness/pull/82) |
| Fixtures, blank templates, expected-output examples, example conversations | Document | [`backend/fixtures`](../backend/fixtures): golden, templates, conversations | [R13](../backend/tests/asks/test_r13_all_fictional_inputs_included.py); docs/examples |
| State diagrams or tables, tool schemas, decision rules | Document | README tables, [docs/tool-schemas.md](tool-schemas.md), [docs/decision-rules.md](decision-rules.md) | [R34](../backend/tests/asks/test_r34_readme_states_dependencies_checks_approv.py) |
| Structured JSON plus readable summaries; each recommendation traces to evidence | Document | JSON artifacts and Markdown documents | [D36](decisions.md), [D38](decisions.md); docs/examples |
| Brief demo of both agents, an approval and change-and-recovery | Verified in the running app | [recordings/walkthrough](../recordings/walkthrough/)/*.webm; make demo | [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py), [R54](../backend/tests/asks/test_r54_recorded_real_claude_run_ours.py) |
| Known limitations and what to build next | Document | README Limitations and Next steps | [R50](../backend/tests/asks/test_r50_repo_readme_fixtures_demo_limitations.py) |

### What we look for

| Criterion | Status | Met by | Proof |
|---|---|---|---|
| Same runtime, separate instructions and tool permissions | Tests | Two agent folders on one runtime | [R12](../backend/tests/asks/test_r12_agents_define_purpose_instructions_tools.py), [R52](../backend/tests/asks/test_r52_agents_tools_model_are_plug_ins_ours.py), [R7](../backend/tests/asks/test_r07_control_tools_per_agent.py) |
| Recommendations link to sources the tools returned | Verified in the running app | Citations by source id and excerpt | [R20](../backend/tests/asks/test_r20_competitor_table_and_linked_source_list.py), [R27](../backend/tests/asks/test_r27_use_research_by_id_and_version.py); fixed in [#64](https://github.com/sralli/agent-harness/pull/64) |
| Missing or conflicting facts lead to useful questions | Tests | Gap and counsel questions | [R19](../backend/tests/asks/test_r19_facts_vendor_claims_inferences_unknowns.py), [R23](../backend/tests/asks/test_r23_ask_about_missing_technical_detail.py) |
| Patent Agent completes forms from source facts | Tests | Forms with field states | [R29](../backend/tests/asks/test_r29_fill_disclosure_and_filing_worksheet_thr.py), [R30](../backend/tests/asks/test_r30_field_states_complete_missing_needs_coun.py) |
| Changed facts update recommendations and documents; unrelated work kept | Tests | Stale marks, recheck, per-invention lineage | [R37](../backend/tests/asks/test_r37_changed_inputs_mark_work_stale_and_reche.py), [R48](../backend/tests/asks/test_r48_change_and_recovery_demo.py); [D38](decisions.md) |
| Approval and restart work in code, not narration | Tests | Gateway and recovery tests | [R44](../backend/tests/asks/test_r44_exact_action_reject_does_nothing_edits_r.py), [R45](../backend/tests/asks/test_r45_no_duplicate_records_or_sends.py) |
| Keep the implementation small and readable | Judgement | ruff, pyright strict and import-linter layer rules in make check | [D26](decisions.md) (a judgement) |

## Beyond the brief

Extras I added on top of the criteria (asks R51 to R59 in [asks.md](asks.md)):

* Streaming chat with a Stop button ([D37](decisions.md))
* Chat sidebar and threads per user ([D39](decisions.md))
* Run reports with numbered citations ([D36](decisions.md))
* Usable documents: report, memo, counsel packets ([D38](decisions.md))
* Artifact viewer and downloads
* Recheck button and change card ([D33](decisions.md))
* Code mode with a tool mode toggle ([D32](decisions.md))
* Prompt caching, trimming and compaction ([D34](decisions.md))
* Routing eval against Opus labels
* Routing with conversation context ([D35](decisions.md))
* Live recordings of real Claude runs
* Sign-up and login
* Live tracker with a Why panel
* Parallel read-only sub-agents
* Read-call reuse (275 to 179 calls)
* Legal boundary check on every document
* Plug-in agents from manifests
* Postgres counsel firm and boot recovery

## What the audits found

Gaps that tests did not catch, found by the audits and by live browser tests, and fixed. The affected asks are in the first column.

| Ask | Fixed in | Gap |
|---|---|---|
| [R4](../backend/tests/asks/test_r04_clarify_when_unclear.py) | [#64](https://github.com/sralli/agent-harness/pull/64) | fake model never asked a clarifying question |
| [R11](../backend/tests/asks/test_r11_survive_restart_conversations_checkpoint.py) | [#64](https://github.com/sralli/agent-harness/pull/64) | boot recovery was not wired |
| [R12](../backend/tests/asks/test_r12_agents_define_purpose_instructions_tools.py) | [#64](https://github.com/sralli/agent-harness/pull/64) | plug-in agents needed runtime edits |
| [R15](../backend/tests/asks/test_r15_segment_geography_boundary.py) | [#64](https://github.com/sralli/agent-harness/pull/64) | scope questions were not shown |
| [R23](../backend/tests/asks/test_r23_ask_about_missing_technical_detail.py) | [#64](https://github.com/sralli/agent-harness/pull/64) | gap questions not shown; counsel question lost for other users (#61) |
| [R24](../backend/tests/asks/test_r24_independent_claims_families_exact_ids_an.py) | [#64](https://github.com/sralli/agent-harness/pull/64) | source URLs were dropped |
| [R26](../backend/tests/asks/test_r26_one_next_action_per_candidate_with_trade.py) | [#64](https://github.com/sralli/agent-harness/pull/64) | recommendation table lacked sources |
| [R27](../backend/tests/asks/test_r27_use_research_by_id_and_version.py) | [#64](https://github.com/sralli/agent-harness/pull/64) | citations were not by id and version |
| [R39](../backend/tests/asks/test_r39_fixture_replay_mode_and_fake_model_mode.py) | [#64](https://github.com/sralli/agent-harness/pull/64) | user-shared fixtures were undocumented |
| [R50](../backend/tests/asks/test_r50_repo_readme_fixtures_demo_limitations.py) | [#64](https://github.com/sralli/agent-harness/pull/64), [#80](https://github.com/sralli/agent-harness/pull/80) | stale docs; no way to start the app from the README |
| [R6](../backend/tests/asks/test_r06_history_and_separate_user_sessions.py) | [#60](https://github.com/sralli/agent-harness/pull/60), [#78](https://github.com/sralli/agent-harness/pull/78) | thread ownership lost on restart; history 404 after clarify |
| [R42](../backend/tests/asks/test_r42_users_kept_separate.py) | [#60](https://github.com/sralli/agent-harness/pull/60) | thread ownership lost on restart |
| [R2](../backend/tests/asks/test_r02_pick_an_agent_or_route_the_request.py) | [#76](https://github.com/sralli/agent-harness/pull/76) | the brief's Patent example was routed to a question |
| [R28](../backend/tests/asks/test_r28_ask_and_save_the_selection.py) | [#77](https://github.com/sralli/agent-harness/pull/77) | live Patent selection got stuck |
| [R49](../backend/tests/asks/test_r49_every_run_inspectable.py) | [#80](https://github.com/sralli/agent-harness/pull/80) | red history error in the walkthrough |

More on how these were found: [process/README.md](process/README.md). Quality numbers over time: [quality.md](quality.md).
