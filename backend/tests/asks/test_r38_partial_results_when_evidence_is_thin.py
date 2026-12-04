"""R38: Partial results when evidence is thin  (packages: WP12, WP20)"""

from tests.e2e.test_documents_are_data_in_the_app import (
    test_marking_a_draft_ready_gets_a_plain_reason_and_changes_nothing as test_r38_3,
)
from tests.unit.test_wp12_loop import (
    test_tool_call_limit_ends_the_run_partial_with_outputs_saved as test_r38_2,
)
from tests.unit.test_wp12_loop import (
    test_user_saying_mark_it_ready_never_passes_a_failing_gate as test_r38_1,
)
from tests.unit.test_wp20_skills import (
    test_partial_result_report_says_what_is_missing_and_why as test_r38,
)

__all__ = ["test_r38", "test_r38_1", "test_r38_2", "test_r38_3"]
