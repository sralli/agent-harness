"""Live Claude through the LangChain Anthropic chat model. Keys come from the environment only."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from typing import Any, Protocol, cast

from pydantic import BaseModel

from harness.adapters.models.claude_tools import decision_from_reply, tool_definitions
from harness.domain.context import StepContext
from harness.domain.errors import HarnessError, MissingApiKey
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
_CHEAP = frozenset({Purpose.ROUTE, Purpose.VERIFY_RESULTS})
_Messages = list[tuple[str, str]]
_REMINDER = (
    "Reminder: you must call exactly one tool in this reply (a catalog tool or finish_skill). "
    "Do not answer in plain text."
)
_ONE_TOOL = "Respond by calling exactly one tool."


class NoToolCall(HarnessError):
    """Claude replied without a tool call twice in a row on a tool turn."""


class _Reply(Protocol):
    content: Any  # Any: LangChain message content is str or a list of blocks
    tool_calls: list[dict[str, Any]]  # Any: LangChain tool-use blocks: name and args


class _Structured(Protocol):
    async def ainvoke(self, messages: _Messages) -> object: ...  # schema instance or dict


class _Tooled(Protocol):
    async def ainvoke(self, messages: _Messages) -> _Reply: ...


class ChatClient(Protocol):
    """The slice of a LangChain chat model used here."""

    def with_structured_output(self, schema: type[BaseModel], *, method: str) -> _Structured: ...

    async def ainvoke(self, messages: _Messages) -> _Reply: ...


class ToolChatClient(ChatClient, Protocol):
    """A chat client that can take tool definitions (ChatAnthropic can)."""

    def bind_tools(
        self,
        tools: list[dict[str, Any]],  # Any: tool definitions
        *,
        tool_choice: dict[str, str],
        parallel_tool_calls: bool,
    ) -> _Tooled: ...


ClientFactory = Callable[[str], ChatClient]


def anthropic_client_factory(env: Mapping[str, str]) -> ClientFactory:
    """Builds ChatAnthropic lazily; the key is read from `env` and never stored on disk."""

    def make(model: str) -> ChatClient:
        key = env.get("ANTHROPIC_API_KEY")
        if not key:
            raise MissingApiKey("set ANTHROPIC_API_KEY in the environment for live mode")
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model=model, api_key=key)  # type: ignore[arg-type,call-arg]  # pydantic alias args

    return make


class ClaudeModel:
    """Sonnet 5.5 for decisions, Haiku 5.5 for route and cheap checks. Advisor is off by default."""

    def __init__(
        self,
        factory: ClientFactory | None = None,
        advisor_model: str | None = None,
    ) -> None:
        self._factory = factory or anthropic_client_factory(os.environ)
        self._advisor_model = advisor_model  # None: no advisor

    @staticmethod
    def model_for(purpose: Purpose) -> str:
        return HAIKU if purpose in _CHEAP else SONNET

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        facts = json.dumps(inputs.facts, sort_keys=True, default=str)
        if purpose is Purpose.TOOL_CALL:
            return await self._tool_turn(inputs, schema)
        messages: _Messages = [
            ("system", inputs.instructions or f"Decide for purpose {purpose.value}."),
            ("human", facts),
        ]
        if self._advisor_model is not None:
            advice = await self._factory(self._advisor_model).ainvoke(messages)
            messages.append(("human", f"Advisor note: {advice.content}"))
        client = self._factory(self.model_for(purpose)).with_structured_output(
            schema, method="json_schema"
        )
        result = await client.ainvoke(messages)
        if isinstance(result, BaseModel):
            return schema.model_validate(result.model_dump())
        return schema.model_validate(result)  # a dict from the client; validation rejects the rest

    async def _tool_turn[T: BaseModel](self, inputs: ModelInputs, schema: type[T]) -> T:
        """Tool mode: Claude tool use over the step's catalog tools plus `finish_skill`."""
        facts = {k: v for k, v in inputs.facts.items() if k != "tools"}
        messages: _Messages = [
            ("system", f"{inputs.instructions}\n\n{_ONE_TOOL}"),
            ("human", json.dumps(facts, sort_keys=True, default=str)),
        ]
        defs = tool_definitions(inputs.facts.get("tools", []))
        client = cast(ToolChatClient, self._factory(SONNET))
        # Sonnet 5.5 refuses forced tool_choice (any/tool): auto choice, strict tools, one at a time
        tooled = client.bind_tools(defs, tool_choice={"type": "auto"}, parallel_tool_calls=False)
        reply = await tooled.ainvoke(messages)
        if not reply.tool_calls:  # one retry with a reminder, then a typed error, never a finish
            reply = await tooled.ainvoke([*messages, ("system", _REMINDER)])
            if not reply.tool_calls:
                raise NoToolCall("model made no tool call after a retry with a reminder")
        text = reply.content if isinstance(reply.content, str) else ""
        return schema.model_validate(decision_from_reply(list(reply.tool_calls), text))
