"""R51: Parent loop spawns parallel sub-agents (ours)  (packages: WP12, WP15)"""

import pytest


@pytest.mark.xfail(reason="Parent loop spawns parallel sub-agents (ours)", strict=True)
def test_r51() -> None:
    pytest.fail("not implemented: R51")
