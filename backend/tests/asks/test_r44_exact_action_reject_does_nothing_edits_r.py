"""R44: Exact action; reject does nothing; edits re-approved  (packages: WP14, WP11)"""

import pytest


@pytest.mark.xfail(reason="Exact action; reject does nothing; edits re-approved", strict=True)
def test_r44() -> None:
    pytest.fail("not implemented: R44")
