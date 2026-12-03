"""R29: Fill disclosure and filing worksheet through a tool  (packages: WP19, WP08)"""

from tests.workflow.test_wp19_patent_skills_b import (  # noqa: F401
    DoorStub,
    door,
    test_field_states_match_the_baseline,
)


async def test_r29(door: DoorStub) -> None:  # noqa: F811
    await test_field_states_match_the_baseline(door)
