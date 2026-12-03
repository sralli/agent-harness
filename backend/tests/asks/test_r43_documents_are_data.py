"""R43: Documents are data  (packages: WP05, WP24)"""

import pytest


@pytest.mark.xfail(reason="Documents are data", strict=True)
def test_r43() -> None:
    pytest.fail("not implemented: R43")
