"""R48: Change and recovery demo  (packages: WP21, WP25, WP20)"""

from tests.unit.test_wp20_skills import (
    test_explain_change_names_every_changed_field_and_its_input as test_r48,
)
from tests.unit.wp21.test_change_tracker import (
    test_boot_hashes_fixtures_and_a_new_member_reopens_affected_work as test_r48_1,
)
from tests.unit.wp25.test_demo_and_record import (
    test_the_story_runs_offline_on_the_fake_model as test_r48_2,
)

__all__ = ["test_r48", "test_r48_1", "test_r48_2"]
