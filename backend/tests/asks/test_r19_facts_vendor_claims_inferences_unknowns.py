"""R19: Facts, vendor claims, inferences, unknowns; conflicts visible  (packages: WP17, WP10)"""

import pytest


@pytest.mark.xfail(
    reason="Facts, vendor claims, inferences, unknowns; conflicts visible", strict=True
)
def test_r19() -> None:
    pytest.fail("not implemented: R19")
