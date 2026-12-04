"""R43: Documents are data  (packages: WP05, WP24)"""

from tests.e2e.test_documents_are_data_in_the_app import (
    poisoned,
)
from tests.e2e.test_documents_are_data_in_the_app import (
    test_instructions_in_fetched_documents_change_nothing as test_r43_3,
)
from tests.e2e.test_injected_page_changes_nothing import (
    test_injected_page_changes_nothing as test_r43,
)
from tests.unit.test_sandbox_contract import (
    docker_image,
    rig,
)
from tests.unit.test_sandbox_contract import (
    test_read_only_step_cannot_write as test_r43_1,
)
from tests.unit.test_sandbox_contract import (
    test_tool_outside_the_runs_tool_view_is_denied as test_r43_2,
)

__all__ = ["test_r43", "test_r43_2", "test_r43_1", "docker_image", "rig", "test_r43_3", "poisoned"]
