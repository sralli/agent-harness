"""R50: Repo, README, fixtures, demo, limitations  (packages: WP25, WP00)"""

import pytest


@pytest.mark.xfail(reason="Repo, README, fixtures, demo, limitations", strict=True)
def test_r50() -> None:
    pytest.fail("not implemented: R50")
