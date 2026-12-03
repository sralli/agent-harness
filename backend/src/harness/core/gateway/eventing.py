"""Tells the chat and tracker when a tool call saved an artifact."""

from __future__ import annotations

from typing import Any

from harness.domain.context import StepContext
from harness.domain.results import HarnessEvent, ToolResult
from harness.domain.types import EventKind, ToolOutcome
from harness.ports import Clock, EventSink, ToolPort


class EventingToolPort:
    """Wraps a ToolPort and emits artifact.saved after an OK artifacts.save."""

    def __init__(self, inner: ToolPort, events: EventSink, clock: Clock) -> None:
        self._inner = inner
        self._events = events
        self._clock = clock

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        result = await self._inner.call(ctx, tool, args)
        if tool == "artifacts.save" and result.outcome is ToolOutcome.OK:
            await self._events.emit(
                HarnessEvent(
                    kind=EventKind.ARTIFACT_SAVED,
                    user_id=ctx.user_id,
                    run_id=ctx.run_id,
                    thread_id=ctx.thread_id,
                    at=self._clock.now(),
                    payload={
                        "artifact_id": result.data["artifact_id"],
                        "version": result.data["version"],
                    },
                )
            )
        return result
