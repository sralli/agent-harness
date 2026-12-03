"""R25: Feature-by-reference matrix  (packages: WP18)"""

from tests.workflow.test_wp18_patent_skills_a import (  # noqa: F401
    test_no_cell_says_absent_without_a_reviewed_scope,
    toolbox,
    world_dir,
)

from harness.adapters.tools import FixtureToolbox


async def test_r25(toolbox: FixtureToolbox) -> None:  # noqa: F811
    await test_no_cell_says_absent_without_a_reviewed_scope(toolbox)
