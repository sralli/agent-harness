"""R17: Fetch pages; snippets are not evidence  (packages: WP16, WP08)"""

from tests.unit.wp08.conftest import faults, toolbox, world_dir
from tests.unit.wp08.test_tools import test_search_results_are_not_evidence as test_r17
from tests.unit.wp16.test_research_skills_a import (
    test_failing_page_is_unverified_never_a_fact as test_r17_1,
)
from tests.unit.wp16.test_research_skills_a import (
    test_snippets_never_become_findings as test_r17_2,
)

__all__ = ["world_dir", "faults", "toolbox", "test_r17", "test_r17_1", "test_r17_2"]
