"""R37: Changed inputs mark work stale and recheck  (packages: WP21, WP23)"""

import pytest


@pytest.mark.xfail(reason="Changed inputs mark work stale and recheck", strict=True)
def test_r37() -> None:
    pytest.fail("not implemented: R37")
