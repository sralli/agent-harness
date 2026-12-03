"""R4: Clarify when unclear  (packages: WP13)"""

import pytest


@pytest.mark.xfail(reason="Clarify when unclear", strict=True)
def test_r04() -> None:
    pytest.fail("not implemented: R4")
