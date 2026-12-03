"""R38: Partial results when evidence is thin  (packages: WP12, WP20)"""

import pytest


@pytest.mark.xfail(reason="Partial results when evidence is thin", strict=True)
def test_r38() -> None:
    pytest.fail("not implemented: R38")
