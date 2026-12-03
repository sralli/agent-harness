"""R17: Fetch pages; snippets are not evidence  (packages: WP16, WP08)"""

import pytest


@pytest.mark.xfail(reason="Fetch pages; snippets are not evidence", strict=True)
def test_r17() -> None:
    pytest.fail("not implemented: R17")
