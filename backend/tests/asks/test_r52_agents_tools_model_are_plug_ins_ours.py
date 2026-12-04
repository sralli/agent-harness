"""R52: Agents, tools, model are plug-ins (ours)  (packages: WP03, WP06)"""

from tests.e2e.test_plugin_agent_in_the_app import (
    test_a_dropped_in_agent_runs_with_its_own_tools_and_is_denied_the_rest as test_r52_3,
)
from tests.unit.test_sdk_generator import test_agent_views_match_the_catalog as test_r52
from tests.unit.test_wp03_runtime import (
    test_scaffolded_third_agent_loads_and_runs_without_harness_changes as test_r52_1,
)
from tests.unit.test_wp12_loop import (
    test_every_turn_writes_a_step_record_with_the_contract_fields as test_r52_2,
)

__all__ = ["test_r52", "test_r52_1", "test_r52_2", "test_r52_3"]
