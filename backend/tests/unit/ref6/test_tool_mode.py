"""REF6: the execution-mode switch, tool turns through the door, Claude tool definitions."""

from __future__ import annotations

import importlib.util
import io
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic import BaseModel
from tests.support import ALICE, make_ctx
from tests.unit.test_wp12_loop import Rig

from harness.adapters.memory import MemoryToolCallLog
from harness.adapters.models.claude import ClaudeModel
from harness.adapters.models.claude_tools import catalog_name, tool_definitions, wire_name
from harness.adapters.models.fake_rules.tool_call import plan_next
from harness.api.settings import Settings, execution_mode
from harness.core.loop.tool_turns import ToolTurnRunner
from harness.domain.context import StepContext
from harness.domain.decisions import ToolCallDecision
from harness.domain.errors import MissingSetting, NotFound
from harness.domain.keys import tool_call_key
from harness.domain.records import RunRecord, StepRecord
from harness.domain.results import Limits, ModelInputs, ToolResult
from harness.domain.tools import CATALOG
from harness.domain.types import CodeRunStatus, ExecutionMode, Purpose, RunStatus, ToolOutcome

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = (
    "from harness_sdk import artifacts, finish\n"
    "a = artifacts.save('k', 'one')\nb = artifacts.save('k', 'two')\nfinish('ok')\n"
)


def test_the_default_mode_is_code_and_a_bad_value_is_refused() -> None:
    assert execution_mode({}) is ExecutionMode.CODE
    assert execution_mode({"HARNESS_EXECUTION_MODE": "tools"}) is ExecutionMode.TOOLS
    with pytest.raises(MissingSetting):
        execution_mode({"HARNESS_EXECUTION_MODE": "both"})
    env = {"HARNESS_JWT_SECRET": "s" * 32, "HARNESS_DATABASE_URL": "postgresql://x"}
    assert Settings.from_env(env).execution_mode is ExecutionMode.CODE
    assert Settings.from_env({**env, "HARNESS_EXECUTION_MODE": "tools"}).execution_mode is (
        ExecutionMode.TOOLS
    )


def test_records_default_to_code_mode() -> None:
    assert RunRecord.model_fields["mode"].default is ExecutionMode.CODE
    assert StepRecord.model_fields["mode"].default is ExecutionMode.CODE


class _Door:
    """A ToolPort that logs the call keys it was given and answers like a saved artifact."""

    def __init__(self, log: MemoryToolCallLog) -> None:
        self.keys: list[str] = []
        self._log = log
        self.ran = 0

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        key = tool_call_key(ctx, tool, args)
        self.keys.append(key)
        self.ran += 1
        return ToolResult(
            tool=tool,
            outcome=ToolOutcome.OK,
            call_key=key,
            data={"artifact_id": "a", "version": 1},
            error=None,
        )


class _Scripted:
    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        assert purpose is Purpose.TOOL_CALL
        facts = inputs.facts
        return schema.model_validate(plan_next(SCRIPT, "s", facts["params"], facts["history"]))


async def test_each_turn_is_one_call_with_its_own_key_and_a_rerun_gets_the_same_keys() -> None:
    door = _Door(MemoryToolCallLog())
    runner = ToolTurnRunner(_Scripted(), door)
    ctx = make_ctx()
    limits = Limits(max_sdk_calls=10)
    first = await runner.run(ctx, SCRIPT, ["harness_sdk"], limits, ("artifacts.save",))
    again = await runner.run(ctx, SCRIPT, ["harness_sdk"], limits, ("artifacts.save",))
    assert first.status is CodeRunStatus.OK and first.result == "ok"
    assert [c.position for c in first.calls] == [0, 1]
    assert len(set(door.keys[:2])) == 2  # a different turn is a different call
    assert door.keys[:2] == door.keys[2:]  # the same step again: the same keys (door reuses)
    assert first.code_hash == again.code_hash


async def test_the_call_budget_and_the_tool_view_are_kept() -> None:
    door = _Door(MemoryToolCallLog())
    runner = ToolTurnRunner(_Scripted(), door)
    out = await runner.run(
        make_ctx(), SCRIPT, ["harness_sdk"], Limits(max_sdk_calls=1), ("artifacts.save",)
    )
    assert out.status is CodeRunStatus.LIMIT_EXCEEDED and len(out.calls) == 1
    assert out.error == "SDK call limit"


def test_a_script_that_fails_ends_as_an_error_finish() -> None:
    answer = plan_next("raise RuntimeError('boom')\n", "s", None, [])
    decision = ToolCallDecision.model_validate(answer)
    assert decision.action.kind == "finish" and "boom" in (decision.action.error or "")  # type: ignore[union-attr]


def test_a_history_that_does_not_match_the_script_is_an_error_not_a_guess() -> None:
    bad = [{"tool": "docs.list", "args": {}, "outcome": "ok", "data": {}, "error": None}]
    answer = plan_next(SCRIPT, "s", None, bad)
    assert answer["action"]["kind"] == "finish" and "differs" in answer["action"]["error"]


def test_claude_tool_definitions_come_from_the_catalog() -> None:
    defs = tool_definitions(["artifacts.save", "packets.request_send"])
    assert [d["name"] for d in defs] == ["artifacts__save", "packets__request_send", "finish_skill"]
    save = CATALOG["artifacts.save"]
    catalog = save.input_model.model_json_schema()["properties"]
    sent = defs[0]["input_schema"]["properties"]
    assert sent == {k: {f: v for f, v in p.items() if f != "default"} for k, p in catalog.items()}
    assert defs[0]["input_schema"]["required"] == sorted(catalog)  # the model chooses every value
    assert defs[0]["strict"] is True
    assert defs[0]["description"] == save.description
    assert catalog_name(wire_name("packets.request_send")) == "packets.request_send"
    with pytest.raises(NotFound):
        tool_definitions(["nope.nothing"])


class _Reply:
    def __init__(self, calls: list[dict[str, Any]], content: str = "") -> None:
        self.tool_calls, self.content = calls, content


class _Chat:
    def __init__(self, reply: _Reply) -> None:
        self.reply = reply
        self.bound: list[dict[str, Any]] = []

    def bind_tools(
        self, tools: list[dict[str, Any]], *, tool_choice: dict[str, str], parallel_tool_calls: bool
    ) -> _Chat:
        self.bound = tools
        self.choice = (tool_choice, parallel_tool_calls)
        return self

    async def ainvoke(self, messages: list[tuple[str, str]]) -> _Reply:
        return self.reply


async def _claude(reply: _Reply) -> tuple[ToolCallDecision, _Chat]:
    chat = _Chat(reply)
    model = ClaudeModel(lambda _m: chat)  # type: ignore[arg-type,return-value]
    facts = {"skill": "s", "tools": ["artifacts.save"], "history": [], "params": None}
    inputs = ModelInputs(facts=facts, instructions="do it")
    out = await model.decide(Purpose.TOOL_CALL, inputs, ToolCallDecision, make_ctx())
    return out, chat


async def test_claude_tool_use_becomes_a_call_and_finish_ends_the_step() -> None:
    call = {"name": "artifacts__save", "args": {"kind": "k", "content": "c"}}
    out, chat = await _claude(_Reply([call]))
    assert out.action.kind == "call_tool" and out.action.tool == "artifacts.save"  # type: ignore[union-attr]
    assert [d["name"] for d in chat.bound] == ["artifacts__save", "finish_skill"]
    done, _ = await _claude(_Reply([{"name": "finish_skill", "args": {"result": "r"}}]))
    assert done.action.kind == "finish" and done.action.result == "r"  # type: ignore[union-attr]
    assert chat.choice == ({"type": "auto"}, False)  # never forced, one at a time


async def test_a_reply_without_a_proper_tool_call_fails_the_step() -> None:
    two = [{"name": "artifacts__save", "args": {}}, {"name": "artifacts__save", "args": {}}]
    many, _ = await _claude(_Reply(two))
    assert many.action.kind == "finish" and "2 tool calls" in (many.action.error or "")  # type: ignore[union-attr]
    bare, _ = await _claude(_Reply([{"name": "finish_skill", "args": {}}]))
    assert bare.action.kind == "finish" and "without a result" in (bare.action.error or "")  # type: ignore[union-attr]


async def test_the_mode_is_recorded_on_the_run_and_every_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tests.unit.test_wp12_loop as base

    for mode in ExecutionMode:
        monkeypatch.setattr(base, "MODE", mode)
        rig = Rig(tmp_path / mode.value, base._policy_saver_then_finish, "saver", base.SAVER)
        result = await rig.loop.start(ALICE, "t1", "run1", "go")
        assert result.status == "done"
        run = await rig.runs.get(ALICE, "run1")
        assert run is not None and run.mode is mode
        steps = await rig.records()
        assert steps and {s.mode for s in steps} == {mode}
        skill_step = steps[0]
        assert skill_step.skill == "saver@3" and skill_step.code_hash  # saved the same way


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


async def test_the_comparison_runs_both_modes_with_identical_results() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        compare = _load("compare_modes_script", ROOT / "scripts" / "compare_modes.py")
    finally:
        sys.path.remove(str(ROOT / "scripts"))
    code = await compare.measure(ExecutionMode.CODE)
    tools = await compare.measure(ExecutionMode.TOOLS)
    assert compare.differences(code, tools) == []  # same artifacts, calls, approvals, sends
    assert code.run_modes == {"code"} and tools.run_modes == {"tools"}
    assert code.step_modes == {"code"} and tools.step_modes == {"tools"}

    # code mode with a model writer lists the documents once per agent, for the model's brief
    def lists(m: Any) -> int:  # Any: a Measured
        return sum(c == "docs.list" for calls in m.step_calls.values() for c in calls)

    assert code.tool_calls - tools.tool_calls == lists(code) - lists(tools) >= 0
    assert tools.tool_calls > 0
    assert code.model_by_purpose["tool_call"] == 0 and tools.model_by_purpose["tool_call"] > 0
    assert len(tools.story.deliveries) == len(code.story.deliveries) >= 1
    text = compare.report(code, tools)
    assert "## Tool calls per step" in text and "## Approvals and send-once" in text
    assert io.StringIO(text).readline().startswith("# Tool mode vs code mode")


async def test_the_history_reports_the_run_mode_and_unknown_without_a_run() -> None:
    from harness.adapters.memory import MemoryArtifactStore, MemoryRunStore, MemoryStepStore
    from harness.api.agui.history import RunHistoryReader

    runs = MemoryRunStore()
    reader = RunHistoryReader(MemoryStepStore(), MemoryToolCallLog(), MemoryArtifactStore(), runs)
    assert (await reader.read(ALICE, "nope")).execution_mode.kind == "unknown"  # type: ignore[union-attr]
    now = datetime(2026, 1, 1, tzinfo=UTC)
    run = RunRecord(
        run_id="r", thread_id="t", user_id=ALICE, agent="research", status=RunStatus.RUNNING,
        created_at=now, updated_at=now, mode=ExecutionMode.TOOLS,
    )  # fmt: skip
    await runs.put(run)
    assert (await reader.read(ALICE, "r")).execution_mode == "tools"


async def test_a_model_that_never_calls_a_tool_fails_the_step_without_raising() -> None:
    chat = _Chat(_Reply([], "prose"))
    model = ClaudeModel(lambda _m: chat)  # type: ignore[arg-type,return-value]
    runner = ToolTurnRunner(model, _Door(MemoryToolCallLog()))
    out = await runner.run(
        make_ctx(), SCRIPT, ["harness_sdk"], Limits(max_sdk_calls=5), ("artifacts.save",)
    )
    assert out.status is not CodeRunStatus.OK and "without a tool call" in (out.error or "")
