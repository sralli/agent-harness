"""R27: Use research by id and version  (packages: WP19, WP10)"""

from tests.e2e.test_patent_cites_research import (
    test_the_recommendation_cites_the_research_run_by_id_and_version as test_r27_2,
)
from tests.e2e.test_patent_cites_research import (
    test_with_no_research_run_the_recommendation_says_unknown_and_still_runs as test_r27_3,
)
from tests.unit.test_evidence import (
    test_changed_content_makes_next_version_unchanged_returns_same as test_r27,
)
from tests.workflow.test_wp19_patent_skills_b import (
    door,
)
from tests.workflow.test_wp19_patent_skills_b import (
    test_all_four_candidates_get_a_recommendation as test_r27_1,
)

__all__ = ["test_r27", "test_r27_1", "door", "test_r27_2", "test_r27_3"]
