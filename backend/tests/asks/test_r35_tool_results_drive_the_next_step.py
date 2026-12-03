"""R35: Tool results drive the next step  (packages: WP12, WP22)"""

from tests.unit.test_fake_rules import (
    engine,
    registry,
)
from tests.unit.test_fake_rules import (
    test_one_item_does_not_spawn_and_skills_run_in_order as test_r35,
)
from tests.unit.test_wp12_loop import (
    test_every_turn_writes_a_step_record_with_the_contract_fields as test_r35_1,
)

__all__ = ["test_r35", "test_r35_1", "registry", "engine"]
