"""R20: Competitor table and linked source list  (packages: WP17, WP10)"""

from tests.unit.wp17 import test_research_skills_b as wp17


async def test_r20() -> None:
    await wp17.test_every_matrix_cell_has_an_excerpt_or_says_unknown()
    await wp17.test_research_run_matches_the_golden_output()
