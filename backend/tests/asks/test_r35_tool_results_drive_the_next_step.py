"""R35: Tool results drive the next step  (packages: WP12, WP22)"""

import pytest


@pytest.mark.xfail(reason="Tool results drive the next step", strict=True)
def test_r35() -> None:
    pytest.fail("not implemented: R35")
