"""R18: Keep source ids, dates, geography, units  (packages: WP17, WP10)"""

from tests.e2e.test_publication_urls_in_the_app import (
    test_every_member_keeps_the_url_the_fixture_gave as test_r18_1,
)
from tests.unit.wp17 import test_research_skills_b as wp17


async def test_r18() -> None:
    await wp17.test_reviews_keep_ids_dates_regions_and_text_as_written()
    await wp17.test_missing_keyword_volume_stays_unknown()


__all__ = ["test_r18", "test_r18_1"]
