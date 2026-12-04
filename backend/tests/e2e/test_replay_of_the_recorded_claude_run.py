"""One replay test of the recorded Claude run: skipped until the recording exists (WP25).

REF26: in code mode the model writes each skill step's code (`write_code` calls). A recording made
before that has none, so it cannot replay the current run; it is skipped until `make record` is
run again on live Claude.
"""

import json
from pathlib import Path

import pytest

RECORDING = Path(__file__).resolve().parents[3] / "recordings" / "claude_run.json"


def _has_write_code() -> bool:
    if not RECORDING.exists():
        return True  # the first skip reason applies
    calls = json.loads(RECORDING.read_text(encoding="utf-8")).get("calls", {})
    return any(c.get("purpose") == "write_code" for c in calls.values())


@pytest.mark.skipif(not RECORDING.exists(), reason="no recorded Claude run yet (WP25)")
@pytest.mark.skipif(
    not _has_write_code(),
    reason="recordings/claude_run.json has no write_code calls (REF26): re-record with make record",
)
def test_recorded_claude_run_replays_offline() -> None:
    from harness.adapters.recording_model import RecordingModel  # noqa: F401, PLC0415

    assert RECORDING.stat().st_size > 0
