# ruff: noqa: F401, E501
"""The brief's named cases, one entry each, so `pytest tests/e2e` shows them all.

Each import re-runs the package test that proves the case against the fixture world.
"""

from tests.e2e.test_plugin_agent_in_the_app import (
    test_a_dropped_in_agent_runs_with_its_own_tools_and_is_denied_the_rest as test_plugin_agent_in_the_app,
)
from tests.unit.test_auth import (
    test_user_b_gets_404_for_user_a_thread_artifact_approval_and_step as test_user_isolation,
)
from tests.unit.test_auth import world
from tests.unit.test_gateway import (
    test_denied_tool_has_no_effect_is_logged_and_readable as test_blocked_tool,
)
from tests.unit.test_gateway import (
    test_safe_tool_timeout_retries_twice_then_partial as test_tool_timeout_gives_partial_result,
)
from tests.unit.test_wp03_runtime import (
    test_scaffolded_third_agent_loads_and_runs_without_harness_changes as test_plugin_without_runtime_edits,
)
from tests.unit.test_wp12_loop import (
    test_a_failing_skill_is_retried_twice_then_the_run_is_partial as test_retries_end_in_partial_work,
)
from tests.unit.test_wp12_loop import (
    test_tool_call_limit_ends_the_run_partial_with_outputs_saved as test_call_limit_keeps_partial_work,
)
from tests.unit.test_wp12_loop import (
    test_user_saying_mark_it_ready_never_passes_a_failing_gate as test_insufficient_evidence_blocks_readiness,
)
from tests.unit.wp08.conftest import faults, toolbox, world_dir
from tests.unit.wp14.test_approvals import (
    test_edited_arguments_need_a_new_approval as test_edit_needs_fresh_approval,
)
from tests.unit.wp14.test_approvals import (
    test_reject_changes_nothing as test_rejected_approval_causes_no_action,
)
from tests.unit.wp16.test_research_skills_a import (
    test_duplicate_company_becomes_one_row as test_duplicate_competitors_do_not_inflate,
)
from tests.unit.wp16.test_research_skills_a import (
    test_failing_page_is_unverified_never_a_fact as test_failed_fetch_stays_unverified,
)
from tests.unit.wp17.test_research_skills_b import (
    test_conflicting_price_shows_both_values_with_sources as test_conflicting_prices_stay_visible,
)
from tests.unit.wp17.test_research_skills_b import (
    test_missing_keyword_volume_stays_unknown as test_missing_data_stays_unknown,
)
from tests.unit.wp21.test_change_tracker import (
    test_closer_prior_art_marks_only_invention_one_work_stale as test_change_and_recovery_demo,
)
from tests.unit.wp21.test_change_tracker import (
    test_kill_during_form_write_then_restart_gives_one_form_and_one_done_step as test_restart_during_write_no_duplicate,
)
from tests.unit.wp21.test_change_tracker import (
    test_kill_during_send_then_restart_gives_one_delivery as test_restart_during_handoff_no_duplicate,
)
from tests.workflow.test_wp18_patent_skills_a import (
    test_two_member_family_stays_one_with_both_statuses as test_family_members_do_not_inflate,
)
from tests.workflow.test_wp19_patent_skills_b import door
from tests.workflow.test_wp19_patent_skills_b import (
    test_mark_it_ready_leaves_a_blocked_packet_blocked as test_patent_packet_stays_blocked_when_asked_to_finish,
)
