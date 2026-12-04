"""REF10: tool mode gets the step's input artifacts; the demo's direct calls use the tool budget."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic import BaseModel
from tests.support import ALICE, make_ctx

from harness.adapters.memory import MemoryArtifactStore
from harness.core.loop import tool_turns
from harness.core.loop.input_summary import input_artifacts, required_inputs
from harness.core.loop.tool_turns import ToolTurnRunner
from harness.domain.decisions import FinishSkill, ToolCallDecision
from harness.domain.records import ArtifactRecord
from harness.domain.results import CodeRunResult, Limits, ModelInputs, Skill
from harness.domain.types import CodeRunStatus, ExecutionMode, Purpose

ROOT = Path(__file__).resolve().parents[4]


def _load(name: str, path: Path) -> ModuleType:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(ROOT / "scripts"))


async def _store() -> MemoryArtifactStore:
    store = MemoryArtifactStore()
    await store.save(
        ArtifactRecord(
            artifact_id="leads-1",
            version=2,
            kind="competitor-leads",
            user_id=ALICE,
            content=json.dumps({"leads": [1, 2, 3], "note": "x"}),
            content_hash="h",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    return store


async def test_input_artifacts_lists_id_kind_version_and_a_compact_summary() -> None:
    store = await _store()
    out = await input_artifacts(store, ALICE, ["leads-1@2", "leads-1@2", "gone@1"])
    assert out == [
        {
            "artifact_id": "leads-1",
            "kind": "competitor-leads",
            "version": 2,
            "summary": "keys: leads[3], note",
        },
        {
            "artifact_id": "gone",
            "kind": "Unknown",
            "version": 1,
            "summary": "Unknown: not found",
        },
    ]  # deduplicated; a ref with no record stays, marked Unknown


def test_required_inputs_is_the_skills_input_paragraph() -> None:
    text = 'Intro.\n\nInput: `PARAMS = {"selected": []}`,\nset by the loop.\n\n1. Does it.'
    assert required_inputs(text) == 'Input: `PARAMS = {"selected": []}`, set by the loop.'
    assert required_inputs("No such paragraph.").startswith("Unknown")


async def test_the_model_is_given_the_input_refs_and_the_skills_required_inputs() -> None:
    seen: list[ModelInputs] = []

    class Model:
        async def decide[T: BaseModel](
            self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: Any
        ) -> T:
            seen.append(inputs)
            return schema.model_validate(ToolCallDecision(action=FinishSkill(result="ok")))

    skill = Skill(
        name="s", version="1", description="d", script="", scripts=[], tools=[],
        instructions="Input: the competitor-leads artifact.\n\nDo it.",
    )  # fmt: skip
    refs = await input_artifacts(await _store(), ALICE, ["leads-1@2"])
    out = await ToolTurnRunner(Model(), None).run(  # type: ignore[arg-type]
        make_ctx(), "", ["harness_sdk"], Limits(), ("artifacts.get",), skill, None,
        {"request": "r", "input_artifacts": refs},
    )  # fmt: skip
    assert out.status is CodeRunStatus.OK
    facts = seen[0].facts
    assert facts["input_artifacts"][0]["artifact_id"] == "leads-1"
    assert facts["input_artifacts"][0]["version"] == 2
    assert facts["required_inputs"].startswith("Input: the competitor-leads")
    assert "input_artifacts" in seen[0].instructions and "artifacts.get" in seen[0].instructions


async def test_the_loop_step_passes_its_input_refs_in_tool_mode_only() -> None:
    from harness.core.loop.code_step import CodeStep

    store = await _store()
    seen: list[dict[str, Any] | None] = []

    class Runner:
        async def run(self, *args: Any) -> CodeRunResult:
            seen.append(args[-1])
            return CodeRunResult(code_hash="h", status=CodeRunStatus.OK, calls=[], result="{}")

    class Deps:
        def __init__(self, mode: ExecutionMode) -> None:
            self.mode, self.artifacts = mode, store
            self.code_runs = _Sink()
            self.events = None
            self.clock = _Clock()

    # the request is built before the runner is called; reading it needs only the step's parts
    from harness.core.loop import code_step

    async def no_emit(*_a: Any, **_k: Any) -> None:
        return None

    for mode, expect in ((ExecutionMode.TOOLS, True), (ExecutionMode.CODE, False)):
        step = CodeStep.__new__(CodeStep)
        step._d = Deps(mode)  # type: ignore[assignment,attr-defined]
        step._runner = Runner()  # type: ignore[assignment,attr-defined]
        from harness.domain.loop import AgentManifest

        step._m = AgentManifest(  # type: ignore[attr-defined]
            name="a", purpose="p", instructions="i", phases=[], tools=[], skills=[], limits=Limits()
        )
        orig = code_step.emit
        code_step.emit = no_emit  # type: ignore[assignment]
        try:
            state: Any = {"message": "m", "refs": ["leads-1@2"], "run_id": "r"}
            base = _base()
            await step.run(state, make_ctx(), base, None, ("print(1)", ["harness_sdk"]))
        finally:
            code_step.emit = orig
        request = seen[-1]
        assert (request is not None) is expect
        if request is not None:
            assert request["input_artifacts"][0]["kind"] == "competitor-leads"


class _Clock:
    def now(self) -> datetime:
        return datetime(2026, 1, 1, tzinfo=UTC)


class _Sink:
    async def save(self, _row: object) -> None:
        return None


def _base() -> Any:
    from harness.domain.records import StepRecord
    from harness.domain.types import StepStatus

    return StepRecord(
        step_id="s", run_id="r", thread_id="t", user_id=ALICE, agent="a", phase="p",
        status=StepStatus.RUNNING, mode=ExecutionMode.TOOLS, attempt=1,
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
    )  # fmt: skip


async def test_the_demos_direct_skill_calls_use_the_tool_mode_budget_in_tool_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    demo = _load("demo_ref10", ROOT / "scripts" / "demo.py")
    seen: list[tuple[Limits, Any]] = []

    async def spy(
        self: Any, ctx: Any, code: Any, mods: Any, limits: Limits, tools: Any,
        skill: Any = None, params: Any = None, request: Any = None,
    ) -> CodeRunResult:  # fmt: skip
        seen.append((limits, request))
        return CodeRunResult(code_hash="h", status=CodeRunStatus.OK, calls=[], result="{}")

    monkeypatch.setattr(tool_turns.ToolTurnRunner, "run", spy)
    for mode in (ExecutionMode.TOOLS, ExecutionMode.CODE):
        world = demo.World(tmp_path / mode.value, io.StringIO(), mode)
        process = demo.Process(world, None)
        if mode is ExecutionMode.TOOLS:
            await process.skill("validate-fields", {"forms": {}})
    manifest = process.registry.get("patent")
    limits, request = seen[0]
    assert limits == manifest.limits_for(True) != manifest.limits
    assert limits.wall_seconds > demo.SKILL_LIMITS.wall_seconds
    assert "input_artifacts" in request
    assert len(seen) == 1  # code mode never reached the tool-turn runner


def test_compare_modes_live_without_a_key_says_so_and_exits_2(
    capsys: pytest.CaptureFixture[str],
) -> None:
    live = _load("compare_live_ref10", ROOT / "scripts" / "compare_modes_live.py")
    assert live.main({}) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


async def test_a_non_json_finish_is_sent_back_then_fails_the_step() -> None:
    seen: list[ModelInputs] = []
    answers = ["the forms are filled", '{"forms": []}']

    class Model:
        async def decide[T: BaseModel](
            self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: Any
        ) -> T:
            seen.append(inputs.model_copy(deep=True))
            text = answers.pop(0) if answers else "still prose"
            return schema.model_validate(ToolCallDecision(action=FinishSkill(result=text)))

    skill = Skill(
        name="s", version="1", description="d", script="finish(json.dumps(out))\n", scripts=[],
        tools=[], instructions="Do it.",
    )  # fmt: skip
    run = ToolTurnRunner(Model(), None)  # type: ignore[arg-type]
    out = await run.run(make_ctx(), "", [], Limits(), (), skill, None, None)
    assert out.status is CodeRunStatus.OK
    assert out.result == '{"forms": []}'
    assert seen[0].facts["script"].startswith("finish(json.dumps(out))")
    assert seen[1].facts["history"][-1]["tool"] == "finish_skill"
    assert "finish_rejected" not in seen[1].facts

    out = await run.run(make_ctx(), "", [], Limits(), (), skill, None, None)
    assert out.status is CodeRunStatus.FAILED
    assert out.error == "finish_skill result is not JSON"
