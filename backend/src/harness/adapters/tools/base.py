"""Handler base class and the toolbox that runs handlers and turns failures into results.

The toolbox is what the tool door (WP04) calls once permission, budget and logging are done.
It never raises: every outcome comes back as a ToolResult.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, ValidationError

from harness.domain.context import StepContext
from harness.domain.errors import NotFound, ToolFailure, ToolTimeout
from harness.domain.keys import tool_call_key
from harness.domain.results import ToolResult
from harness.domain.tools import CATALOG
from harness.domain.types import ToolOutcome


class FaultSwitches:
    """Test switches. Set `timeout_tools` to make those tools time out."""

    def __init__(self, timeout_tools: set[str] | None = None) -> None:
        self.timeout_tools: set[str] = timeout_tools if timeout_tools is not None else set()


class ToolHandler[I: BaseModel, O: BaseModel](ABC):
    """One tool. Subclasses set `name` (a CATALOG key) and implement `handle`."""

    name: str
    # Set only when a tool returns richer values than the catalog model allows (typed Unknown).
    output_model: type[BaseModel] | None = None

    @abstractmethod
    async def handle(self, ctx: StepContext, args: I) -> O: ...

    async def run(self, ctx: StepContext, raw: dict[str, Any]) -> dict[str, Any]:  # Any: JSON
        spec = CATALOG[self.name]
        try:
            parsed: I = spec.input_model.model_validate(raw)  # pyright: ignore[reportAssignmentType]
        except ValidationError as exc:
            raise ToolFailure(f"bad input: {exc.error_count()} errors") from exc
        out = await self.handle(ctx, parsed)
        model = self.output_model or spec.output_model
        return model.model_validate(out.model_dump()).model_dump(mode="json")


class FixtureToolbox:
    def __init__(self, handlers: list[ToolHandler[Any, Any]], faults: FaultSwitches) -> None:
        self._handlers = {h.name: h for h in handlers}
        self._faults = faults

    def names(self) -> list[str]:
        return sorted(self._handlers)

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        key = tool_call_key(ctx, tool, args)
        handler = self._handlers.get(tool)
        if handler is None:
            return _result(tool, key, ToolOutcome.FAILED, error=f"no such tool: {tool}")
        if tool in self._faults.timeout_tools:
            return _result(tool, key, ToolOutcome.TIMEOUT, error="injected timeout")
        try:
            data = await handler.run(ctx, args)
        except ValidationError as exc:  # inside the handler: the fixture or output is wrong
            return _result(
                tool, key, ToolOutcome.FAILED, error=f"bad fixture data: {exc.error_count()} errors"
            )
        except ToolTimeout as exc:
            return _result(tool, key, ToolOutcome.TIMEOUT, error=str(exc))
        except ValueError as exc:  # bad fixture data (JSON, schema): a typed failure, not a crash
            return _result(tool, key, ToolOutcome.FAILED, error=f"bad fixture data: {exc}")
        except (ToolFailure, NotFound) as exc:
            return _result(tool, key, ToolOutcome.FAILED, error=str(exc))
        return _result(tool, key, ToolOutcome.OK, data=data)


def _result(
    tool: str,
    key: str,
    outcome: ToolOutcome,
    data: dict[str, Any] | None = None,  # Any: JSON
    error: str | None = None,
) -> ToolResult:
    return ToolResult(tool=tool, outcome=outcome, call_key=key, data=data or {}, error=error)
