"""R23: Ask about missing technical detail  (packages: WP18)"""

import pytest


@pytest.mark.xfail(reason="Ask about missing technical detail", strict=True)
def test_r23() -> None:
    pytest.fail("not implemented: R23")
