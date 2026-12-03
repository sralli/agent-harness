"""R50: Repo, README, fixtures, demo, limitations  (packages: WP25, WP00)"""

from tests.unit.wp25.test_demo_and_record import (
    test_the_story_runs_offline_on_the_fake_model as test_r50_1,
)
from tests.unit.wp25.test_readme import (
    test_every_ask_r1_to_r59_is_in_the_table_with_its_tests as test_r50_2,
)
from tests.unit.wp25.test_readme import (
    test_readme_covers_every_item_in_what_to_submit as test_r50,
)

__all__ = ["test_r50", "test_r50_1", "test_r50_2"]
