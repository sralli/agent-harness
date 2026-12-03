"""R30: Field states complete, missing, needs counsel  (packages: WP19)"""

import pytest


@pytest.mark.xfail(reason="Field states complete, missing, needs counsel", strict=True)
def test_r30() -> None:
    pytest.fail("not implemented: R30")
