"""R55: Routing eval against Opus labels (ours)  (packages: WP13)"""

import pytest
from tests.unit.test_wp13_router import test_the_eval_runs_offline_from_recorded_labels


async def test_r55(monkeypatch: pytest.MonkeyPatch) -> None:
    """The routing eval scores the router against recorded Opus labels, offline."""
    await test_the_eval_runs_offline_from_recorded_labels(monkeypatch)
