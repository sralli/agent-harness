"""R10: Approval before mock sends  (packages: WP14, WP11)"""

import pytest


@pytest.mark.xfail(reason="Approval before mock sends", strict=True)
def test_r10() -> None:
    pytest.fail("not implemented: R10")
