"""R34: README states, dependencies, checks, approvals  (packages: WP25, WP00)"""

import pytest


@pytest.mark.xfail(reason="README states, dependencies, checks, approvals", strict=True)
def test_r34() -> None:
    pytest.fail("not implemented: R34")
