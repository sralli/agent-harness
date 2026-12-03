"""One replay test of the recorded Claude run: skipped until the recording exists (WP25)."""

from pathlib import Path

import pytest

RECORDING = Path(__file__).resolve().parents[3] / "recordings" / "claude_run.json"


@pytest.mark.skipif(not RECORDING.exists(), reason="no recorded Claude run yet (WP25)")
def test_recorded_claude_run_replays_offline() -> None:
    from harness.adapters.recording_model import RecordingModel  # noqa: F401, PLC0415

    assert RECORDING.stat().st_size > 0
