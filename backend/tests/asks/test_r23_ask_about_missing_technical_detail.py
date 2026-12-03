"""R23: Ask about missing technical detail  (packages: WP18)"""

from tests.workflow.test_wp18_patent_skills_a import (  # noqa: F401
    test_gap_question_not_invented,
    toolbox,
    world_dir,
)

from harness.adapters.tools import FixtureToolbox


async def test_r23(toolbox: FixtureToolbox) -> None:  # noqa: F811
    await test_gap_question_not_invented(toolbox)
