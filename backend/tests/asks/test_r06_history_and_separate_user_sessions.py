"""R6: History and separate user sessions  (packages: WP01, WP02)"""

from tests.unit.test_agui import Rig, rig  # noqa: F401
from tests.unit.test_agui import test_history_returns_same_steps_as_stream as test_r06
from tests.unit.test_agui import test_other_users_thread_and_history_look_missing as test_r06_1
from tests.unit.test_auth import World, world  # noqa: F401
from tests.unit.test_auth import (
    test_new_sign_up_sees_no_runs_artifacts_or_approvals as test_r06_2,
)
from tests.unit.test_auth import (
    test_user_b_gets_404_for_user_a_thread_artifact_approval_and_step as test_r06_3,
)

__all__ = ["rig", "world", "test_r06", "test_r06_1", "test_r06_2", "test_r06_3"]
