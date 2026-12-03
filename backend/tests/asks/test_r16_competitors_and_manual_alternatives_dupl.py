"""R16: Competitors and manual alternatives, duplicates resolved  (packages: WP16, WP15)"""

from tests.unit.wp15.test_sub_agent_checks import (
    test_one_failing_worker_keeps_its_siblings_results as test_r16_1,
)
from tests.unit.wp16.test_research_skills_a import (
    test_duplicate_company_becomes_one_row as test_r16,
)

__all__ = ["test_r16", "test_r16_1"]
