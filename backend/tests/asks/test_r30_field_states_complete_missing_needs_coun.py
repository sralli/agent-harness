"""R30: Field states complete, missing, needs counsel  (packages: WP19)"""

from tests.workflow.test_wp19_patent_skills_b import (  # noqa: F401
    DoorStub,
    door,
    test_field_states_match_the_baseline,
)


async def test_r30(door: DoorStub) -> None:  # noqa: F811
    await test_field_states_match_the_baseline(door)
