"""R24: Independent claims, families, exact ids and statuses  (packages: WP18, WP08)"""

from tests.unit.wp08.conftest import faults, toolbox, world_dir
from tests.unit.wp08.test_tools import test_patent_ids_statuses_families_and_conflicts as test_r24
from tests.workflow.test_wp18_patent_skills_a import (
    test_two_member_family_stays_one_with_both_statuses as test_r24_1,
)

__all__ = ["faults", "test_r24", "test_r24_1", "toolbox", "world_dir"]
