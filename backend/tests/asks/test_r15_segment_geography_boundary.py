"""R15: Segment, geography, boundary  (packages: WP16)"""

from tests.unit.wp16.test_research_skills_a import run_skill, saved


async def test_r15() -> None:
    scope = await saved(await run_skill("scope-research"), "research-scope")
    for field in ("segment", "geography", "boundary"):
        assert scope[field]["state"] == "known"
    assert scope["questions"] == []  # nothing material is missing, so nothing is asked
