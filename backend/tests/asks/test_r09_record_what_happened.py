"""R9: Record what happened  (packages: WP04, WP23)"""

import pytest


@pytest.mark.xfail(reason="Record what happened", strict=True)
def test_r09() -> None:
    pytest.fail("not implemented: R9")
