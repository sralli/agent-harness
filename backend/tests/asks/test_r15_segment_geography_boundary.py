"""R15: Segment, geography, boundary  (packages: WP16)"""

from tests.e2e.test_questions_in_the_app import (
    no_market,
)
from tests.e2e.test_questions_in_the_app import (
    test_a_missing_segment_and_geography_are_asked_before_research_goes_on as test_r15_1,
)
from tests.e2e.test_questions_in_the_app import (
    test_a_request_that_names_segment_and_geography_asks_nothing as test_r15_2,
)
from tests.unit.wp16.test_research_skills_a import run_skill, saved


async def test_r15() -> None:
    scope = await saved(await run_skill("scope-research"), "research-scope")
    for field in ("segment", "geography", "boundary"):
        assert scope[field]["state"] == "known"
    assert scope["questions"] == []  # nothing material is missing, so nothing is asked


__all__ = ["test_r15", "test_r15_1", "test_r15_2", "no_market"]
