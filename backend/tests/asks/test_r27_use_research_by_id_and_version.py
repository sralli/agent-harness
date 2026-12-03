"""R27: Use research by id and version  (packages: WP19, WP10)"""

import pytest


@pytest.mark.xfail(reason="Use research by id and version", strict=True)
def test_r27() -> None:
    pytest.fail("not implemented: R27")
