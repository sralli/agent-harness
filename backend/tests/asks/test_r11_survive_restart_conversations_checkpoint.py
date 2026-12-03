"""R11: Survive restart: conversations, checkpoints, artifacts, approvals  (packages: WP00, WP21)"""

import pytest


@pytest.mark.xfail(
    reason="Survive restart: conversations, checkpoints, artifacts, approvals", strict=True
)
def test_r11() -> None:
    pytest.fail("not implemented: R11")
