"""REF7: Claude adapter request shape on Sonnet 5.5: structured outputs, auto tool choice."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel
from tests.support import make_ctx

from harness.adapters.models.claude import ClaudeModel
from harness.adapters.models.claude_tools import tool_definitions
from harness.domain.decisions import RouteDecision, ToolCallDecision
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

CALL = {"name": "artifacts__save", "args": {"kind": "k", "content": "c"}}


class _Reply:
    def __init__(self, calls: list[dict[str, Any]]) -> None:
        self.tool_calls, self.content = calls, ""


class _Chat:
    def __init__(self, replies: list[_Reply]) -> None:
        self.replies = replies
        self.sent: list[list[Any]] = []
        self.structured: dict[str, Any] = {}
        self.bind: dict[str, Any] = {}
        self.other_kwargs: dict[str, Any] = {}

    def with_structured_output(self, schema: type[BaseModel], **kw: Any) -> _Chat:
        self.structured = {"schema": schema, **kw}
        return self

    def bind_tools(self, tools: list[dict[str, Any]], **kw: Any) -> _Chat:
        self.bind = {"tools": tools, **kw}
        return self

    async def ainvoke(self, messages: list[Any]) -> Any:
        self.sent.append(messages)
        if self.structured:
            return self.structured["schema"].model_validate({"agent": "a", "reason": "r"})
        return self.replies.pop(0)


def _model(chat: _Chat) -> ClaudeModel:
    return ClaudeModel(lambda _m: chat)  # type: ignore[arg-type,return-value]


_INPUTS = ModelInputs(
    facts={"skill": "s", "tools": ["artifacts.save"], "history": [], "params": None},
    instructions="do it",
)


@pytest.mark.parametrize("purpose", [Purpose.ROUTE, Purpose.NEXT_ACTION])
async def test_decisions_use_json_schema_structured_output(purpose: Purpose) -> None:
    chat = _Chat([])
    await _model(chat).decide(purpose, _INPUTS, RouteDecision, make_ctx())
    assert chat.structured["method"] == "json_schema"
    assert chat.bind == {}  # no tools, so no forced tool_choice anywhere


async def test_tool_turn_uses_auto_choice_and_strict_tools() -> None:
    chat = _Chat([_Reply([CALL])])
    out = await _model(chat).decide(Purpose.TOOL_CALL, _INPUTS, ToolCallDecision, make_ctx())
    assert out.action.kind == "call_tool"  # type: ignore[union-attr]
    assert chat.bind["tool_choice"] == {"type": "auto"}
    assert chat.bind["parallel_tool_calls"] is False
    assert not chat.structured
    for tool in chat.bind["tools"]:
        assert tool["strict"] is True
        assert tool["input_schema"]["additionalProperties"] is False
        assert "required" in tool["input_schema"]
    assert "exactly one tool" in chat.sent[0][0].content[0]["text"]
    assert len(chat.sent) == 1


async def test_no_tool_call_retries_once_with_a_reminder() -> None:
    chat = _Chat([_Reply([]), _Reply([CALL])])
    out = await _model(chat).decide(Purpose.TOOL_CALL, _INPUTS, ToolCallDecision, make_ctx())
    assert out.action.kind == "call_tool"  # type: ignore[union-attr]
    assert len(chat.sent) == 2
    assert chat.sent[1][-1].type == "human"
    assert "exactly one tool" in chat.sent[1][-1].content[0]["text"]


async def test_two_replies_without_a_tool_call_fail_the_step_as_a_result() -> None:
    chat = _Chat([_Reply([]), _Reply([])])
    out = await _model(chat).decide(Purpose.TOOL_CALL, _INPUTS, ToolCallDecision, make_ctx())
    assert out.action.kind == "finish" and "without a tool call" in (out.action.error or "")  # type: ignore[union-attr]
    assert len(chat.sent) == 2


def test_forms_fill_keeps_its_map_field_open() -> None:
    (fill, _finish) = tool_definitions(["forms.fill"])[0], None
    fields = fill["input_schema"]["properties"]["fields"]
    assert fields["additionalProperties"] == {"type": "string"}
    assert fill["input_schema"]["additionalProperties"] is False
