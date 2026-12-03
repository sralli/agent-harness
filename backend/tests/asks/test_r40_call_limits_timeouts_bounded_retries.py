"""R40: Call limits, timeouts, bounded retries  (packages: WP04)"""

import pytest


@pytest.mark.xfail(reason="Call limits, timeouts, bounded retries", strict=True)
def test_r40() -> None:
    pytest.fail("not implemented: R40")
