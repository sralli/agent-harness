"""R14: Max five competitors and five families  (packages: WP07)"""

import pytest


@pytest.mark.xfail(reason="Max five competitors and five families", strict=True)
def test_r14() -> None:
    pytest.fail("not implemented: R14")
