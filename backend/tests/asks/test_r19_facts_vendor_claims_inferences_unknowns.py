"""R19: Facts, vendor claims, inferences, unknowns; conflicts visible  (packages: WP17, WP10)"""

from tests.unit.wp17 import test_research_skills_b as wp17


async def test_r19() -> None:
    await wp17.test_findings_are_typed_and_every_fact_has_a_saved_excerpt()
    await wp17.test_conflicting_price_shows_both_values_with_sources()
