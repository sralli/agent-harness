"""R31: Versioned counsel packet  (packages: WP19, WP10)"""

from tests.unit.test_evidence import (
    test_changed_content_makes_next_version_unchanged_returns_same as test_r31,
)
from tests.workflow.test_wp19_patent_skills_b import (
    door,
)
from tests.workflow.test_wp19_patent_skills_b import (
    test_two_selected_candidates_get_two_packets as test_r31_1,
)

__all__ = ["test_r31", "test_r31_1", "door"]
