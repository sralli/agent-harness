"""R8: Errors, timeouts, execution limits  (packages: WP04, WP05, WP12)"""

from tests.unit.test_gateway import test_safe_tool_timeout_retries_twice_then_partial as test_r08
from tests.unit.test_sandbox_contract import (
    docker_image,
    rig,
)
from tests.unit.test_sandbox_contract import (
    test_sdk_call_limit_gives_a_partial_result as test_r08_1,
)
from tests.unit.test_sandbox_contract import (
    test_wall_clock_limit_gives_a_partial_result as test_r08_2,
)
from tests.unit.test_wp12_loop import (
    test_a_failing_skill_is_retried_twice_then_the_run_is_partial as test_r08_3,
)

__all__ = ["test_r08", "test_r08_1", "test_r08_2", "test_r08_3", "docker_image", "rig"]
