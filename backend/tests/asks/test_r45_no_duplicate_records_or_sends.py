"""R45: No duplicate records or sends  (packages: WP14, WP21, WP08)"""

import pytest


@pytest.mark.xfail(reason="No duplicate records or sends", strict=True)
def test_r45() -> None:
    pytest.fail("not implemented: R45")
