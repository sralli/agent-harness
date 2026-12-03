"""R13: All fictional inputs included  (packages: WP07)"""

import pytest


@pytest.mark.xfail(reason="All fictional inputs included", strict=True)
def test_r13() -> None:
    pytest.fail("not implemented: R13")
