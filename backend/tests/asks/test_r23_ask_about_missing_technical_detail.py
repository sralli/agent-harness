"""R23: Ask about missing technical detail  (packages: WP18)"""

from tests.e2e.test_questions_in_the_app import (
    test_a_missing_note_detail_is_asked_only_for_a_selected_candidate as test_r23_1,
)
from tests.workflow.test_wp18_patent_skills_a import (  # noqa: F401
    test_gap_question_not_invented,
    toolbox,
    world_dir,
)

from harness.adapters.tools import FixtureToolbox


async def test_r23(toolbox: FixtureToolbox) -> None:  # noqa: F811
    await test_gap_question_not_invented(toolbox)


__all__ = ["test_r23", "test_r23_1"]
