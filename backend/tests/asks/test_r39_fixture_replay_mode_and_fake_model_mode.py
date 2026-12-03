"""R39: Fixture/replay mode and fake-model mode  (packages: WP09, WP22)"""

import pytest


@pytest.mark.xfail(reason="Fixture/replay mode and fake-model mode", strict=True)
def test_r39() -> None:
    pytest.fail("not implemented: R39")
