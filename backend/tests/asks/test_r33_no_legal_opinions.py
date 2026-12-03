"""R33: No legal opinions  (packages: WP20)"""

from tests.unit.test_wp20_skills import (
    test_legal_boundary_check_blocks_opinion_phrase as test_r33_1,
)
from tests.unit.test_wp20_skills import (
    test_legal_boundary_check_passes_a_neutral_draft as test_r33,
)

__all__ = ["test_r33", "test_r33_1"]
