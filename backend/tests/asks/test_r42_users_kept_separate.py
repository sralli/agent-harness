"""R42: Users kept separate  (packages: WP01)"""

import pytest


@pytest.mark.xfail(reason="Users kept separate", strict=True)
def test_r42() -> None:
    pytest.fail("not implemented: R42")
