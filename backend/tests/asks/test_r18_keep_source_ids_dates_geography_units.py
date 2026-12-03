"""R18: Keep source ids, dates, geography, units  (packages: WP17, WP10)"""

from tests.unit.wp17 import test_research_skills_b as wp17


async def test_r18() -> None:
    await wp17.test_reviews_keep_ids_dates_regions_and_text_as_written()
    await wp17.test_missing_keyword_volume_stays_unknown()
