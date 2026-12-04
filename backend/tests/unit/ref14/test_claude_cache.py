"""REF14: the request Claude receives: where the cache breakpoints sit and what stays byte-stable.

The payloads are built by the real ChatAnthropic request builder with a dummy key and are never
sent: no network.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_anthropic import ChatAnthropic
from pydantic import BaseModel
from tests.support import make_ctx

from harness.adapters.models.claude import ClaudeModel
from harness.adapters.models.claude_request import (
    decision_messages,
    sorted_tools,
    summary_request,
    tool_messages,
)
from harness.adapters.models.claude_tools import tool_definitions
from harness.domain.decisions import RouteDecision, SummarizeOut
from harness.domain.results import ContextView, ModelInputs
from harness.domain.types import Purpose

TOOLS = ["artifacts.save", "packets.request_send"]


def row(n: int) -> dict[str, Any]:
    return {
        "tool": "artifacts.save",
        "args": {"kind": "k", "content": f"c{n}"},
        "outcome": "ok",
        "data": {"artifact_id": f"a{n}", "version": 1},
        "error": None,
    }


def inputs(n: int, **facts: Any) -> ModelInputs:
    base = {"skill": "s", "params": {"p": 1}, "tools": TOOLS, "history": [row(i) for i in range(n)]}
    return ModelInputs(facts={**base, **facts}, instructions="do the job")


def payload(messages: list[Any], tools: list[str] | None = None) -> dict[str, Any]:
    chat = ChatAnthropic(model="claude-sonnet-5-5", api_key="dummy")  # type: ignore[arg-type,call-arg]
    bound = chat.bind_tools(
        sorted_tools(tool_definitions(tools or TOOLS)),
        tool_choice={"type": "auto"},
        parallel_tool_calls=False,
    )
    return chat._get_request_payload(messages, **bound.kwargs)  # pyright: ignore[reportPrivateUsage,reportAttributeAccessIssue]


def marked(node: object, path: str = "") -> list[str]:
    """Where `cache_control` appears in a payload, as paths."""
    found: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():  # pyright: ignore[reportUnknownVariableType]
            if k == "cache_control":
                found.append(path)
            found += marked(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):  # pyright: ignore[reportUnknownVariableType]
            found += marked(v, f"{path}/{i}")
    return found


def stripped(node: object) -> object:
    if isinstance(node, dict):
        return {k: stripped(v) for k, v in node.items() if k != "cache_control"}  # pyright: ignore
    if isinstance(node, list):
        return [stripped(v) for v in node]  # pyright: ignore
    return node


def test_tool_turn_has_three_breakpoints_system_stable_facts_and_the_tail() -> None:
    p = payload(tool_messages(inputs(2), "one tool"))
    assert marked(p["system"]) == ["/0"]
    assert marked(p["messages"]) == ["/0/content/0", "/4/content/0"]
    assert p["messages"][0]["content"][0]["text"].startswith("{")  # the stable facts
    assert p["messages"][4]["content"][0]["type"] == "tool_result"  # the tail marker is hoisted
    assert len(marked(p)) <= 4


def test_the_first_turn_has_two_breakpoints() -> None:
    p = payload(tool_messages(inputs(0), "one tool"))
    assert marked(p["messages"]) == ["/0/content/0"] and marked(p["system"]) == ["/0"]


def test_the_prefix_is_byte_identical_between_consecutive_turns() -> None:
    turns = [payload(tool_messages(inputs(n), "one tool")) for n in range(1, 6)]
    for earlier, later in zip(turns, turns[1:], strict=False):
        assert json.dumps(earlier["system"]) == json.dumps(later["system"])
        assert json.dumps(earlier["tools"]) == json.dumps(later["tools"])
        cut = len(earlier["messages"])
        # everything the earlier request sent is still there, unchanged, except the moving marker
        assert json.dumps(stripped(earlier["messages"])) == json.dumps(
            stripped(later["messages"][:cut])
        )
        assert marked(earlier["messages"][:1]) == marked(later["messages"][:1])  # fixed marker kept


def test_the_stable_block_ignores_what_changes_per_turn() -> None:
    a = payload(tool_messages(inputs(1), "x"))
    b = payload(tool_messages(inputs(3, finish_rejected="not json"), "x"))
    assert a["messages"][0] == b["messages"][0]
    assert b["messages"][-1]["content"][-1]["text"] == "not json"


def test_tool_order_is_deterministic() -> None:
    forward = payload(tool_messages(inputs(0), "x"), TOOLS)["tools"]
    backward = payload(tool_messages(inputs(0), "x"), TOOLS[::-1])["tools"]
    assert json.dumps(forward) == json.dumps(backward)
    assert [t["name"] for t in forward] == sorted(t["name"] for t in forward)


def test_a_trimmed_row_is_sent_as_its_stub_and_a_summary_follows_the_stable_block() -> None:
    stub = {**row(0), "trimmed": True, "args_summary": "kind=k", "preview": "p", "note": "n"}
    stub.pop("data")
    view = ContextView(history=[stub, row(1)], first_position=3, summary="earlier: saved a0")
    p = payload(tool_messages(inputs(2).model_copy(update={"context": view}), "x"))
    first = p["messages"][0]["content"]
    assert len(first) == 2 and "earlier: saved a0" in first[1]["text"] and marked(first) == ["/0"]
    ids = [b["id"] for m in p["messages"] if m["role"] == "assistant" for b in m["content"]]
    assert ids == ["call_3", "call_4"]  # ids follow the call position, whatever was folded
    result = json.loads(p["messages"][2]["content"][0]["content"][0]["text"])
    assert result["trimmed"] is True and result["args_summary"] == "kind=k" and "data" not in result


def test_the_summary_request_is_the_tool_request_plus_one_ask_so_the_cache_serves_it() -> None:
    turn = inputs(3)
    ask = turn.model_copy(
        update={"facts": {**turn.facts, "summarize": {"from": 0, "through": 2}, "template": "t"}}
    )
    plain = payload(tool_messages(turn, "x"))
    fork = payload(summary_request(ask, "x"))
    assert fork["system"] == plain["system"] and fork["tools"] == plain["tools"]
    assert fork["messages"][:-1] == plain["messages"][:-1]  # same prefix, same breakpoints
    assert "Summarise" in fork["messages"][-1]["content"][-1]["text"]
    assert len(marked(fork)) <= 4


class _Chat:
    def __init__(self) -> None:
        self.sent: list[list[Any]] = []

    def with_structured_output(self, schema: type[BaseModel], **_: Any) -> _Chat:
        self.schema = schema
        return self

    async def ainvoke(self, messages: list[Any]) -> Any:
        self.sent.append(messages)
        return self.schema.model_validate({"agent": "a", "reason": "r"})


async def test_every_other_purpose_sends_cached_system_text_then_the_facts() -> None:
    chat = _Chat()
    model = ClaudeModel(lambda _m: chat)  # type: ignore[arg-type,return-value]
    await model.decide(
        Purpose.ROUTE,
        ModelInputs(facts={"message": "hi"}, instructions="route it"),
        RouteDecision,
        make_ctx(),
    )
    system, human = chat.sent[0]
    assert system.content == [
        {"type": "text", "text": "route it", "cache_control": {"type": "ephemeral"}}
    ]
    assert json.loads(human.content) == {"message": "hi"}  # facts after the cached prefix
    assert decision_messages("a", "{}")[0].content[0]["cache_control"] == {"type": "ephemeral"}  # type: ignore[index,call-overload]  # pyright: ignore


class _TooledChat:
    def __init__(self, text: str) -> None:
        self.text, self.sent = text, []

    def bind_tools(self, tools: list[dict[str, Any]], **_: Any) -> _TooledChat:
        self.tools = tools
        return self

    async def ainvoke(self, messages: list[Any]) -> Any:
        self.sent.append(messages)
        return type("R", (), {"content": self.text, "tool_calls": []})()


async def test_the_summary_comes_back_as_text_through_the_tool_client() -> None:
    chat = _TooledChat("  saved a0 and a1  ")
    model = ClaudeModel(lambda _m: chat)  # type: ignore[arg-type,return-value]
    turn = inputs(2)
    ask = turn.model_copy(update={"facts": {**turn.facts, "summarize": {"from": 0, "through": 1}}})
    out = await model.decide(Purpose.SUMMARIZE, ask, SummarizeOut, make_ctx())
    assert out.text == "saved a0 and a1" and len(chat.sent) == 1
    assert [t["name"] for t in chat.tools] == sorted(t["name"] for t in chat.tools)
