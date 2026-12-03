"""R12: Agents define purpose, instructions, tools  (packages: WP03, WP17, WP19)"""

import pytest


@pytest.mark.xfail(reason="Agents define purpose, instructions, tools", strict=True)
def test_r12() -> None:
    pytest.fail("not implemented: R12")
