"""R49: Every run inspectable  (packages: WP23)"""

import pytest


@pytest.mark.xfail(reason="Every run inspectable", strict=True)
def test_r49() -> None:
    pytest.fail("not implemented: R49")
