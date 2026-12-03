"""R54: Recorded real Claude run (ours)  (packages: WP09, WP25)

Skipped until WP25 adds recordings/claude_run.json; the key check is a side test only.
"""

from tests.e2e.test_replay_of_the_recorded_claude_run import (
    test_recorded_claude_run_replays_offline as test_r54,
)
from tests.unit.test_model_switch import test_recordings_never_contain_an_api_key as test_r54_1

__all__ = ["test_r54", "test_r54_1"]
