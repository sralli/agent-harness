"""R58: Code mode by default (ours)  (packages: WP05, WP06)"""

import pytest


@pytest.mark.xfail(reason="Code mode by default (ours)", strict=True)
def test_r58() -> None:
    pytest.fail("not implemented: R58")
