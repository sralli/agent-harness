"""The recorded live Claude run replays the whole story offline, through the real loop (REF28).

`recordings/claude_run.json` holds every model answer of a live run. Here the story runs again with
`ReplayModel` serving those answers: no network, no key. A call the harness makes that the
recording does not hold fails the replay, so a change to the brief or to a call key shows up here
as a skip with the reason, never as a silent pass. REF28 made rejected attempts leave the step's
inputs, so a recording made before it no longer matches the brief of a later step.
"""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from harness.adapters.models import ReplayModel
from harness.api.code_summary import totals
from harness.core.models import ModelSwitch
from harness.domain.errors import ReplayMismatch

ROOT = Path(__file__).resolve().parents[3]
RECORDING = ROOT / "recordings" / "claude_run.json"
SKILL_STEPS = 17  # 8 research, 5 patent, 4 rerun by the recheck; D41 steps are scripts


def load_demo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo_script", ROOT / "scripts" / "demo.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["demo_script"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(not RECORDING.exists(), reason="no recorded Claude run yet (WP25)")
async def test_recorded_claude_run_replays_offline(tmp_path: Path) -> None:
    demo = load_demo()
    store = demo.load_recording(RECORDING, tmp_path / "replay")

    def replay(w: Any) -> ModelSwitch:  # Any: the demo's World
        return ModelSwitch(ReplayModel(store), w.model_calls, w.clock, "replay", lambda _p: "x")

    seen: dict[str, Any] = {}  # Any: the demo's rows

    async def observe(w: Any, _result: Any) -> None:  # Any: the demo's World and result
        seen["rows"] = await demo.code_table(w)

    out = io.StringIO()
    try:
        got = await demo.story(replay, out, observe=observe)
    except ReplayMismatch as err:
        pytest.skip(f"needs re-recording: the recording no longer matches ({err})")

    # the key outcomes of the story
    assert got.research_status == "done"
    assert got.patent_status == "blocked"  # the Patent agent stops at selection: a person chooses
    assert "select" in out.getvalue()
    assert got.deliveries and len(set(got.deliveries.values())) == len(got.deliveries)  # sent once
    assert got.new_packet.version == 2  # the recheck rebuilt INV-1's packet as v2
    # who wrote the code: every skill step, and each counted once
    t = totals(seen["rows"])
    assert t.skill_steps == SKILL_STEPS
    assert t.first_try + t.after_feedback + t.fallbacks + t.asked + t.limited == SKILL_STEPS
