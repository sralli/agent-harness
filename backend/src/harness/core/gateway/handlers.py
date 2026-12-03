"""What the door needs from the outside: tool handlers."""

from __future__ import annotations

from typing import Any, Protocol

from harness.domain.context import StepContext
from harness.domain.errors import ToolFailure, ToolTimeout
from harness.domain.types import ToolOutcome, VersionRef
from harness.ports import ToolBackend


class ToolHandler(Protocol):
    """Runs one tool. Raises ToolFailure or ToolTimeout; the door turns them into results."""

    async def __call__(
        self, ctx: StepContext, args: dict[str, Any]
    ) -> dict[str, Any]:  # Any: JSON payload
        ...


class ApprovalRaiser(Protocol):
    """Creates the approval for a send request that passed the door's checks.

    Raises ToolFailure when the packet cannot be approved (missing or stale)."""

    async def raise_send(
        self, ctx: StepContext, recipient: str, packet: VersionRef
    ) -> dict[str, Any]:  # Any: JSON payload of the tool result
        ...


class BackendToolHandler:
    """Runs one tool on a ToolBackend and turns its ToolResult back into the handler contract."""

    def __init__(self, backend: ToolBackend, tool: str) -> None:
        self._backend = backend
        self._tool = tool

    async def __call__(
        self, ctx: StepContext, args: dict[str, Any]
    ) -> dict[str, Any]:  # Any: JSON payload
        result = await self._backend.call(ctx, self._tool, args)
        if result.outcome is ToolOutcome.OK:
            return result.data
        if result.outcome is ToolOutcome.TIMEOUT:
            raise ToolTimeout(result.error or "timeout")
        raise ToolFailure(result.error or f"{self._tool} {result.outcome.value}")


def backend_handlers(backend: ToolBackend) -> dict[str, ToolHandler]:
    return {name: BackendToolHandler(backend, name) for name in backend.names()}
