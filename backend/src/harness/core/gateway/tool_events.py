"""Tells the chat and tracker about every tool call, tied to the step that made it."""

from __future__ import annotations

from typing import Any

from harness.domain.context import StepContext
from harness.domain.keys import stable_hash
from harness.domain.labels import args_summary, call_outcome
from harness.domain.results import HarnessEvent, ToolResult
from harness.domain.types import EventKind, ToolOutcome
from harness.ports import Clock, EventSink, ToolPort


class EventingGateway:
    """A tool door that announces each call as `tool.call` after the inner door has answered.

    A call the inner door answers from its log is announced again with the same call key, so a
    listener that keys on `call_key` shows it once.
    """

    def __init__(self, inner: ToolPort, events: EventSink, clock: Clock) -> None:
        self._inner = inner
        self._events = events
        self._clock = clock

    async def call(
        self, ctx: StepContext, tool: str, args: dict[str, Any]
    ) -> ToolResult:  # Any: JSON payload, the same contract as ToolPort
        result = await self._inner.call(ctx, tool, args)
        await self._events.emit(
            HarnessEvent(
                kind=EventKind.TOOL_CALL,
                user_id=ctx.user_id,
                run_id=ctx.run_id,
                thread_id=ctx.thread_id,
                at=self._clock.now(),
                payload={
                    "call_key": result.call_key,
                    "step_id": ctx.step_id,
                    "tool": tool,
                    "args_summary": args_summary(args),
                    "args_hash": stable_hash(args),
                    "outcome": call_outcome(result.outcome),
                    **({"reason": result.error} if result.outcome is ToolOutcome.DENIED else {}),
                },
            )
        )
        return result
