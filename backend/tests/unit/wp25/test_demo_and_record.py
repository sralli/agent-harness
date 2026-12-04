"""WP25 acceptance tests: the demo story, the recording, and the README."""

from __future__ import annotations

import importlib.util
import io
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic import BaseModel

from harness.adapters.models import ReplayModel
from harness.core.approvals import SendState
from harness.core.models import ModelSwitch
from harness.domain.context import StepContext
from harness.domain.decisions import OUTPUT_SCHEMAS
from harness.domain.errors import UnsafeRecording
from harness.domain.results import ModelInputs
from harness.domain.types import ExecutionMode

ROOT = Path(__file__).resolve().parents[4]
BACKEND_RULES: dict[type[BaseModel], str] = {
    schema: p.value for p, schema in OUTPUT_SCHEMAS.items()
}


def load_demo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo_script", ROOT / "scripts" / "demo.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["demo_script"] = module
    spec.loader.exec_module(module)
    return module


demo = load_demo()
CTX = StepContext(
    user_id=demo.USER, run_id="r", thread_id="t", step_id="s", agent="research", phase="p"
)


class MockStructured:
    """What `with_structured_output(schema)` returns: the fake rules answer for the schema."""

    def __init__(self, schema: type[BaseModel], leak: str | None) -> None:
        self._schema, self._leak = schema, leak

    async def ainvoke(self, messages: list[Any]) -> object:
        from harness.adapters.models.fake_rules import RULES  # noqa: PLC0415
        from harness.domain.types import Purpose  # noqa: PLC0415

        purpose = Purpose(BACKEND_RULES[self._schema])
        facts = json.loads(messages[1].content)
        reference = ""
        if purpose is Purpose.WRITE_CODE:  # a stand-in model that "writes" the skill's script
            system = json.dumps(messages[0].content)
            name = re.search(r"## Skill `([a-z-]+)`", system)
            assert name is not None, "the brief names the skill"
            reference = (ROOT / "backend" / "skills" / name[1] / "scripts" / "run.py").read_text()
        answer = RULES[purpose](ModelInputs(facts=facts, instructions="", reference=reference), CTX)
        if self._leak and "reason" in answer:
            answer["reason"] = self._leak
        return self._schema.model_validate(answer)


class MockClient:
    def __init__(self, model: str, seen: list[str], leak: str | None) -> None:
        self._model, self._seen, self._leak = model, seen, leak

    def with_structured_output(self, schema: type[BaseModel], *, method: str) -> MockStructured:
        self._seen.append(f"{self._model}:{schema.__name__}")
        return MockStructured(schema, self._leak)

    async def ainvoke(self, messages: list[Any]) -> object:
        raise AssertionError("the story never asks for free text")


def mock_factory(seen: list[str], leak: str | None = None):  # noqa: ANN201
    return lambda model: MockClient(model, seen, leak)


# --- the demo story ----------------------------------------------------------------------------
@pytest.mark.parametrize("mode", list(ExecutionMode))
async def test_the_story_runs_offline_on_the_fake_model(mode: ExecutionMode) -> None:
    out = io.StringIO()
    got = await demo.story(demo.build_model, out, mode)  # the same story in both modes (REF6)
    # both agents ran through the same parent loop
    assert got.research_status == "done" and got.patent_status == "blocked"
    # the approved v1 was not sent; INV-4 was sent exactly once (two send calls, one delivery)
    assert len(got.deliveries) == 1, got.deliveries
    # a change: INV-1's packet is stale, the unanswered request is cancelled, the step blocked
    assert len(got.cancelled) == 1
    # the step that built the packet is blocked, and so are the loop steps whose chart and
    # recommendation are now stale; no other step is
    assert "prep-packet-INV-1" in got.blocked
    assert all(b.startswith(("patent-run-s", "prep-packet-INV-1")) for b in got.blocked)
    assert got.untouched, "INV-4's packet stays current"
    assert got.old_send is SendState.BLOCKED
    assert got.new_packet.version == 2 and {r.version for r in got.stale} == {1}
    # lineage reaches the packet, its forms, the claim chart and the recommendation (REF3)
    assert got.stale_kinds == ["counsel_packet", "feature-matrix", "form", "recommendations"]
    assert len(got.stale) == 5  # 2 forms + packet + chart + recommendation, all INV-1's
    text = out.getvalue()
    for heading in ("STALE:", "CANCELLED approvals:", "BLOCKED steps", "UNTOUCHED:"):
        assert heading in text


# --- the recording -----------------------------------------------------------------------------
async def test_record_writes_one_json_file_with_no_key_and_both_models(tmp_path: Path) -> None:
    key = "sk-" + "ant-" + "stand-in-" + "0123456789abcdef"
    seen: list[str] = []
    path = tmp_path / "claude_run.json"
    code = await demo.record_live(
        path, {"ANTHROPIC_API_KEY": key}, io.StringIO(), mock_factory(seen)
    )
    assert code == 0
    text = path.read_text()
    assert key not in text and "sk-ant" not in text
    doc = json.loads(text)
    assert doc["completed"] is True and doc["calls"]
    assert doc["models"] == {
        "decisions": "claude-sonnet-5-5",
        "route_and_checks": "claude-haiku-5-5",
    }
    assert any(s.startswith("claude-haiku-5-5:RouteDecision") for s in seen)
    assert any(s.startswith("claude-sonnet-5-5:NextActionDecision") for s in seen)


async def test_the_recording_replays_the_same_story_offline(tmp_path: Path) -> None:
    path = tmp_path / "claude_run.json"
    await demo.record_live(path, {"ANTHROPIC_API_KEY": "k" * 12}, io.StringIO(), mock_factory([]))
    store = demo.load_recording(path, tmp_path / "replay")

    def replay(w: object) -> ModelSwitch:
        return ModelSwitch(ReplayModel(store), w.model_calls, w.clock, "replay", lambda _p: "x")  # type: ignore[attr-defined]

    first = io.StringIO()
    got = await demo.story(replay, first)
    assert got.patent_status == "blocked" and got.new_packet.version == 2


async def test_no_key_means_no_file_and_a_clear_message(tmp_path: Path) -> None:
    path = tmp_path / "claude_run.json"
    out = io.StringIO()
    assert await demo.record_live(path, {}, out) == 2
    assert not path.exists() and "ANTHROPIC_API_KEY" in out.getvalue()


async def test_an_answer_that_looks_like_a_key_is_refused_and_nothing_is_kept(
    tmp_path: Path,
) -> None:
    path = tmp_path / "claude_run.json"
    leak = "sk-" + "ant-api03-" + "A" * 40
    with pytest.raises(UnsafeRecording):
        await demo.record_live(
            path, {"ANTHROPIC_API_KEY": "k" * 12}, io.StringIO(), mock_factory([], leak)
        )
    assert not path.exists()


def test_the_makefile_has_demo_and_record_and_the_script_reads_only_the_environment() -> None:
    make = (ROOT / "Makefile").read_text()
    assert re.search(r"^demo:", make, re.M) and re.search(r"^record:", make, re.M)
    assert "claude_run.json" in make
    source = (ROOT / "scripts" / "demo.py").read_text()
    assert not re.search(r"dotenv|\.env\b|open\(.*key", source)
