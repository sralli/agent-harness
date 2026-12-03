"""Live Claude through the LangChain Anthropic chat model. Keys come from the environment only."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from pydantic import BaseModel

from harness.domain.context import StepContext
from harness.domain.errors import HarnessError
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
_CHEAP = frozenset({Purpose.ROUTE, Purpose.VERIFY_RESULTS})
_Messages = list[tuple[str, str]]


class MissingApiKey(HarnessError):
    """ANTHROPIC_API_KEY is not set in the environment."""


class _Reply(Protocol):
    content: Any  # Any: LangChain message content is str or a list of blocks


class _Structured(Protocol):
    async def ainvoke(self, messages: _Messages) -> object: ...  # schema instance or dict


class ChatClient(Protocol):
    """The slice of a LangChain chat model used here."""

    def with_structured_output(self, schema: type[BaseModel]) -> _Structured: ...

    async def ainvoke(self, messages: _Messages) -> _Reply: ...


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
        messages: _Messages = [
            ("system", inputs.instructions or f"Decide for purpose {purpose.value}."),
            ("human", facts),
        ]
        if self._advisor_model is not None:
            advice = await self._factory(self._advisor_model).ainvoke(messages)
            messages.append(("human", f"Advisor note: {advice.content}"))
        client = self._factory(self.model_for(purpose)).with_structured_output(schema)
        result = await client.ainvoke(messages)
        if isinstance(result, BaseModel):
            return schema.model_validate(result.model_dump())
        return schema.model_validate(result)  # a dict from the client; validation rejects the rest
