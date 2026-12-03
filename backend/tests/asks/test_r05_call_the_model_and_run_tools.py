"""R5: Call the model and run tools  (packages: WP04, WP08, WP09)"""

from tests.unit.test_gateway import test_same_call_key_runs_once as test_r05
from tests.unit.test_model_switch import (
    test_claude_adapter_with_mocked_client_picks_models as test_r05_2,
)
from tests.unit.wp08.conftest import faults, toolbox, world_dir
from tests.unit.wp08.test_tools import test_same_inputs_give_same_outputs as test_r05_1

__all__ = ["test_r05", "world_dir", "faults", "toolbox", "test_r05_1", "test_r05_2"]
