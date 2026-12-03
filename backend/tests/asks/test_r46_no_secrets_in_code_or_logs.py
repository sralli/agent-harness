"""R46: No secrets in code or logs  (packages: WP24)"""

import pytest


@pytest.mark.xfail(reason="No secrets in code or logs", strict=True)
def test_r46() -> None:
    pytest.fail("not implemented: R46")
