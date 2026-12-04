"""REF9: tool mode on live Claude: strict schemas, the request in the prompt, its own budget."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from tests.support import ALICE
from tests.unit.test_wp12_loop import Rig

from harness.adapters.models.claude_tools import strict_ok, tool_definitions
from harness.adapters.plugins.agents import YamlAgentRegistry
from harness.core.loop import tool_turns
from harness.domain.loop import AgentManifest
from harness.domain.results import CodeRunResult, Limits, ModelInputs
from harness.domain.tools import CATALOG
from harness.domain.types import ExecutionMode, Purpose

ROOT = Path(__file__).resolve().parents[4]


def test_every_catalog_tool_sent_to_claude_passes_the_strict_rules_it_claims() -> None:
    defs = tool_definitions(list(CATALOG))
    assert len(defs) == len(CATALOG) + 1
    for d in defs:
        if d.get("strict"):
            assert strict_ok(d["input_schema"]), d["name"]  # no open-ended dict under strict
        else:
            assert not strict_ok(d["input_schema"]), d["name"]  # unstrict only when it must be
    assert any(not d.get("strict") for d in defs)  # the failing tool is sent without strict
    assert defs[-1]["name"] == "finish_skill" and defs[-1]["strict"] is True


def test_strict_ok_rejects_a_dict_field_and_accepts_closed_objects() -> None:
    closed = {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "additionalProperties": False,
    }
    open_map = {
        "type": "object",
        "properties": {"m": {"type": "object", "additionalProperties": {}}},
    }
    assert strict_ok(closed) and not strict_ok(open_map)


def _real_manifests() -> list[AgentManifest]:
    reg = YamlAgentRegistry(ROOT / "backend" / "agents", ROOT / "backend" / "skills")
    return [reg.get(n) for n in ("research", "patent")]  # type: ignore[attr-defined]


def test_tool_mode_has_a_higher_budget_than_code_mode_and_code_mode_is_unchanged() -> None:
    for m in _real_manifests():
        assert m.tool_limits is not None
        assert m.limits_for(False) is m.limits
        tools = m.limits_for(True)
        assert tools.wall_seconds > 30 and tools.wall_seconds > m.limits.wall_seconds
        assert tools.max_sdk_calls > m.limits.max_sdk_calls


async def test_tool_mode_prompt_has_the_request_the_skill_text_and_its_own_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tests.unit.test_wp12_loop as base

    monkeypatch.setattr(base, "MODE", ExecutionMode.TOOLS)
    orig = YamlAgentRegistry._load  # type: ignore[attr-defined]

    def with_tool_limits(self: YamlAgentRegistry, folder: Path) -> AgentManifest:
        m = orig(self, folder)  # type: ignore[misc]
        return m.model_copy(update={"tool_limits": Limits(wall_seconds=300.0, max_sdk_calls=99)})

    monkeypatch.setattr(YamlAgentRegistry, "_load", with_tool_limits)
    seen_limits: list[Limits] = []
    real_run = tool_turns.ToolTurnRunner.run

    async def spy(
        self: Any, ctx: Any, code: Any, mods: Any, limits: Limits, *a: Any, **k: Any
    ) -> CodeRunResult:
        seen_limits.append(limits)
        return await real_run(self, ctx, code, mods, limits, *a, **k)

    monkeypatch.setattr(tool_turns.ToolTurnRunner, "run", spy)
    rig = Rig(tmp_path, base._policy_saver_then_finish, "saver", base.SAVER)
    sent: list[ModelInputs] = []
    real_decide = rig.model.decide

    async def record(purpose: Purpose, inputs: ModelInputs, schema: Any, ctx: Any) -> Any:
        if purpose is Purpose.TOOL_CALL:
            sent.append(inputs)
        return await real_decide(purpose, inputs, schema, ctx)

    monkeypatch.setattr(rig.model, "decide", record)
    result = await rig.loop.start(ALICE, "t1", "run1", "research smart sensors for farms")
    assert result.status == "done"
    assert sent, "tool mode asked the model for tool turns"
    for inputs in sent:
        assert inputs.facts["user_request"] == "research smart sensors for farms"
        assert "saved_outputs" in inputs.facts and "user_answers" in inputs.facts
        assert inputs.instructions.startswith("b")  # the skill's SKILL.md text
    assert seen_limits and all(
        s.wall_seconds == 300.0 and s.max_sdk_calls <= 99 for s in seen_limits
    )  # not the 30 s code-mode step cap


async def test_a_slow_model_ends_the_step_as_a_limit_not_an_error() -> None:
    import asyncio

    from tests.support import make_ctx

    class Slow:
        async def decide(self, *a: Any, **k: Any) -> Any:
            await asyncio.sleep(5)

    out = await tool_turns.ToolTurnRunner(Slow(), None).run(  # type: ignore[arg-type]
        make_ctx(), "", [], Limits(wall_seconds=0.05), ()
    )
    assert out.error == "wall-clock limit"


def test_strict_tools_make_the_model_choose_every_argument() -> None:
    """A schema default lets the model omit the field: request-handoff once sent to the default
    recipient instead of the one in PARAMS. Every property is required and has no default."""
    from harness.adapters.models.claude_tools import tool_definitions

    send = tool_definitions(["packets.request_send"])[0]
    schema = send["input_schema"]
    assert schema["required"] == ["packet_id", "recipient", "version"]
    assert "default" not in json.dumps(schema)
