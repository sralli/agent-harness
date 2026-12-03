"""R41: Permissions in code  (packages: WP04)"""

import pytest


@pytest.mark.xfail(reason="Permissions in code", strict=True)
def test_r41() -> None:
    pytest.fail("not implemented: R41")
