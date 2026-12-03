"""R22: Extract each invention  (packages: WP18)"""

from tests.workflow.test_wp18_patent_skills_a import (  # noqa: F401
    test_intake_extracts_all_four_inventions,
    toolbox,
    world_dir,
)

from harness.adapters.tools import FixtureToolbox


async def test_r22(toolbox: FixtureToolbox) -> None:  # noqa: F811
    await test_intake_extracts_all_four_inventions(toolbox)
