"""R26: One next action per candidate with tradeoffs  (packages: WP19)"""

from tests.workflow.test_wp19_patent_skills_b import (  # noqa: F401
    DoorStub,
    door,
    test_all_four_candidates_get_a_recommendation,
)


async def test_r26(door: DoorStub) -> None:  # noqa: F811
    await test_all_four_candidates_get_a_recommendation(door)
