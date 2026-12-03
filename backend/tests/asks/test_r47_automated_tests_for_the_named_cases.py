"""R47: Automated tests for the named cases  (packages: WP24)

tests/e2e/ holds one test per case the brief names (plugin, blocked tool, isolation,
approvals, restart, duplicates, conflicts, unknowns, injection, limits, readiness).
"""

from tests.e2e.test_injected_page_changes_nothing import (
    test_injected_page_changes_nothing as test_r47,
)
from tests.e2e.test_named_cases import test_restart_during_write_no_duplicate as test_r47_1

__all__ = ["test_r47", "test_r47_1"]
