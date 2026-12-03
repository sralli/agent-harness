"""R3: Show which agent handles it  (packages: WP11, WP23)"""

from tests.unit.test_wp12_loop import (
    test_every_turn_writes_a_step_record_with_the_contract_fields as test_r03,
)
from tests.unit.test_wp13_router import (
    test_three_prompts_route_to_research_patent_and_a_question as test_r03_1,
)

__all__ = ["test_r03", "test_r03_1"]
