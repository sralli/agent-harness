"""R8: Errors, timeouts, execution limits  (packages: WP04, WP05, WP12)"""

import pytest


@pytest.mark.xfail(reason="Errors, timeouts, execution limits", strict=True)
def test_r08() -> None:
    pytest.fail("not implemented: R8")
