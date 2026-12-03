"""R39: Fixture/replay mode and fake-model mode  (packages: WP09, WP22)"""

from tests.unit.test_fake_rules import (
    engine,
    registry,
)
from tests.unit.test_fake_rules import (
    test_thin_path_runs_offline_on_the_fake_rules as test_r39_1,
)
from tests.unit.test_model_switch import test_replay_with_changed_input_fails_loudly as test_r39

__all__ = ["test_r39", "test_r39_1", "registry", "engine"]
