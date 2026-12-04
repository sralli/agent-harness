"""Live Claude through the LangChain Anthropic chat model. Keys come from the environment only."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from typing import Any, Protocol, cast

from langchain_core.messages import BaseMessage, HumanMessage
from pydantic import BaseModel

from harness.adapters.models.claude_request import (
    content,
    decision_messages,
    reply_text,
    sorted_tools,
    summary_request,
    text_block,
    tool_messages,
)
from harness.adapters.models.claude_tools import decision_from_reply, tool_definitions
from harness.domain.context import StepContext
from harness.domain.decisions import SummarizeOut
from harness.domain.errors import EmptyModelReply, MissingApiKey
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
_CHEAP = frozenset({Purpose.ROUTE, Purpose.VERIFY_RESULTS})
_Messages = list[BaseMessage]
_REMINDER = (
    "Reminder: you must call exactly one tool in this reply (a catalog tool or finish_skill). "
    "Do not answer in plain text."
)
_ONE_TOOL = "Respond by calling exactly one tool."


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
        if purpose is Purpose.TOOL_CALL:
            return await self._tool_turn(inputs, schema)
        if purpose is Purpose.SUMMARIZE and "summarize" in inputs.facts:
            return await self._fold_summary(inputs, schema)
        facts = json.dumps(inputs.facts, sort_keys=True, default=str)
        messages = decision_messages(
            inputs.instructions or f"Decide for purpose {purpose.value}.", facts
        )
        if self._advisor_model is not None:
            advice = await self._factory(self._advisor_model).ainvoke(messages)
            messages.append(HumanMessage(f"Advisor note: {advice.content}"))
        client = self._factory(self.model_for(purpose)).with_structured_output(
            schema, method="json_schema"
        )
        result = await client.ainvoke(messages)
        if isinstance(result, BaseModel):
            return schema.model_validate(result.model_dump())
        return schema.model_validate(result)  # a dict from the client; validation rejects the rest

    def _tooled(self, inputs: ModelInputs) -> _Tooled:
        """The client for a tool turn and for the summary that forks from it: same model, same
        tool definitions in the same order, same tool choice, so both share one cached prefix."""
        defs = sorted_tools(tool_definitions(inputs.facts.get("tools", [])))
        client = cast(ToolChatClient, self._factory(SONNET))
        # Sonnet 5.5 refuses forced tool_choice (any/tool): auto choice, strict tools, one at a time
        return client.bind_tools(defs, tool_choice={"type": "auto"}, parallel_tool_calls=False)

    async def _tool_turn[T: BaseModel](self, inputs: ModelInputs, schema: type[T]) -> T:
        """Tool mode: Claude tool use over the step's catalog tools plus `finish_skill`."""
        tooled = self._tooled(inputs)
        messages = tool_messages(inputs, _ONE_TOOL)
        reply = await tooled.ainvoke(messages)
        if not reply.tool_calls:  # one retry with a reminder; a second miss fails the step
            reply = await tooled.ainvoke(
                [*messages, HumanMessage(content([text_block(_REMINDER)]))]
            )
        text = reply.content if isinstance(reply.content, str) else ""
        return schema.model_validate(decision_from_reply(list(reply.tool_calls), text))

    async def _fold_summary[T: BaseModel](self, inputs: ModelInputs, schema: type[T]) -> T:
        """The summary over the budget: the tool turn request plus one ask, served by its cache."""
        reply = await self._tooled(inputs).ainvoke(summary_request(inputs, _ONE_TOOL))
        text = reply_text(reply.content).strip()
        if not text:
            raise EmptyModelReply("the model answered the summary request without text")
        return schema.model_validate(SummarizeOut(text=text).model_dump())
