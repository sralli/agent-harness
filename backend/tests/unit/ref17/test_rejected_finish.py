"""REF17: a refused finish is part of the history, not a standing order on every later turn."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from tests.support import make_ctx
from tests.unit.ref14.test_claude_cache import payload

from harness.adapters.models.claude_request import tool_messages
from harness.core.loop.tool_turns import ToolTurnRunner
from harness.domain.decisions import CallTool, FinishSkill, ToolCallDecision
from harness.domain.results import Limits, ModelInputs, Skill, ToolResult
from harness.domain.types import CodeRunStatus, Purpose, ToolOutcome

SKILL = Skill(
    name="s", version="1", description="d", script="finish(json.dumps(out))\n", scripts=[],
    tools=[], instructions="Do it.",
)  # fmt: skip


class Scripted:
    """Answers from a list and keeps every request it was sent."""

    def __init__(self, actions: list[Any]) -> None:
        self.actions = actions
        self.seen: list[ModelInputs] = []

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: Any
    ) -> T:
        self.seen.append(inputs.model_copy(deep=True))
        return schema.model_validate(ToolCallDecision(action=self.actions.pop(0)))


class Door:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(self, ctx: Any, tool: str, args: dict[str, Any]) -> ToolResult:
        self.calls.append((tool, args))
        return ToolResult(tool=tool, outcome=ToolOutcome.OK, call_key=f"k{len(self.calls)}")


async def test_prose_finish_is_history_and_the_model_still_makes_its_send_call() -> None:
    model = Scripted(
        [
            FinishSkill(result="I will request the handoff."),  # prose: refused
            CallTool(tool="packets.request_send", args={"recipient": "second-counsel"}),
            FinishSkill(result='{"requested": true}'),
        ]
    )
    door = Door()
    run = ToolTurnRunner(model, door)  # type: ignore[arg-type]
    out = await run.run(make_ctx(), "", [], Limits(), ("packets.request_send",), SKILL)
    assert out.status is CodeRunStatus.OK
    assert [t for t, _ in door.calls] == ["packets.request_send"]
    assert all("finish_rejected" not in m.facts for m in model.seen)
    # the second request shows the model's own refused finish, then the error result
    wire = payload(tool_messages(model.seen[1], "x"), ["packets.request_send"])["messages"]
    assert wire[-2]["role"] == "assistant"
    assert wire[-2]["content"][-1]["name"] == "finish_skill"
    last = wire[-1]["content"][-1]
    assert last["type"] == "tool_result" and "must be JSON text" in last["content"][0]["text"]
    # the third request keeps that exchange and then adds the real call: no standing order
    third = payload(tool_messages(model.seen[2], "x"), ["packets.request_send"])["messages"]
    assert third[-1]["content"][-1]["type"] == "tool_result"
    assert "Finish again" not in str(third)


def test_the_stable_facts_do_not_repeat_the_tool_names() -> None:
    from tests.unit.ref14.test_claude_cache import inputs

    first = payload(tool_messages(inputs(1), "x"))["messages"][0]["content"][0]["text"]
    assert "packets.request_send" not in first and "tools" not in first
