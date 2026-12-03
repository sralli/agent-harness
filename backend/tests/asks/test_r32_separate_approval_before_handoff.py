"""R32: Separate approval before handoff  (packages: WP14, WP19)"""

import pytest


@pytest.mark.xfail(reason="Separate approval before handoff", strict=True)
def test_r32() -> None:
    pytest.fail("not implemented: R32")
