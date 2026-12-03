"""R24: Independent claims, families, exact ids and statuses  (packages: WP18, WP08)"""

from tests.workflow.test_wp18_patent_skills_a import (  # noqa: F401
    test_two_member_family_stays_one_with_both_statuses,
    toolbox,
    world_dir,
)

from harness.adapters.tools import FixtureToolbox


async def test_r24(toolbox: FixtureToolbox) -> None:  # noqa: F811
    await test_two_member_family_stays_one_with_both_statuses(toolbox)
