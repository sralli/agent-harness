"""R33: No legal opinions  (packages: WP20)"""

import pytest


@pytest.mark.xfail(reason="No legal opinions", strict=True)
def test_r33() -> None:
    pytest.fail("not implemented: R33")
