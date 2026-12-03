"""R18: Keep source ids, dates, geography, units  (packages: WP17, WP10)"""

import pytest


@pytest.mark.xfail(reason="Keep source ids, dates, geography, units", strict=True)
def test_r18() -> None:
    pytest.fail("not implemented: R18")
