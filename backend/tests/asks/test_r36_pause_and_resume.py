"""R36: Pause and resume  (packages: WP12, WP02)"""

import pytest


@pytest.mark.xfail(reason="Pause and resume", strict=True)
def test_r36() -> None:
    pytest.fail("not implemented: R36")
