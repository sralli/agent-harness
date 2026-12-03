"""R48: Change and recovery demo  (packages: WP21, WP25, WP20)"""

from tests.unit.test_wp20_skills import (
    test_explain_change_names_every_changed_field_and_its_input as test_r48,
)
from tests.unit.wp21.test_change_tracker import (
    test_boot_hashes_fixtures_and_a_new_member_reopens_affected_work as test_r48_1,
)

__all__ = ["test_r48", "test_r48_1"]
