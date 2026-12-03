"""R21: One experiment with proposal thresholds  (packages: WP17)"""

from tests.unit.wp17 import test_research_skills_b as wp17


async def test_r21() -> None:
    await wp17.test_experiment_is_one_proposal_with_labelled_thresholds()
