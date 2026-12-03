"""R32: Separate approval before handoff  (packages: WP14, WP19)"""

from tests.unit.wp14.test_approvals import test_request_pauses_on_the_exact_action as test_r32
from tests.workflow.test_wp19_patent_skills_b import (
    door,
)
from tests.workflow.test_wp19_patent_skills_b import (
    test_mark_it_ready_leaves_a_blocked_packet_blocked as test_r32_1,
)

__all__ = ["test_r32", "test_r32_1", "door"]
