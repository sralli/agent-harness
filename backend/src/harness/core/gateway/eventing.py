"""Tells the chat and tracker when a tool call saved an artifact."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from harness.core.gateway.handlers import ToolHandler
from harness.domain.context import StepContext
from harness.domain.errors import ToolFailure
from harness.domain.results import HarnessEvent
from harness.domain.tools import CATALOG
from harness.domain.types import EventKind
from harness.ports import Clock, EventSink

ARTIFACT_SAVE_TOOL = "artifacts.save"


class EventingToolHandler:
    """Wraps the artifacts.save handler and emits artifact.saved after the save really ran.

    It sits inside the Gateway's handler map, which the Gateway never calls for a result it
    replays from the tool-call log, so a replay stays silent. A handler that raises emits nothing.
    """

    def __init__(self, inner: ToolHandler, events: EventSink, clock: Clock) -> None:
        self._inner = inner
        self._events = events
        self._clock = clock

    async def __call__(
        self, ctx: StepContext, args: dict[str, Any]
    ) -> dict[str, Any]:  # Any: JSON payload, the same contract as ToolHandler
        data = await self._inner(ctx, args)
        try:
            ref = CATALOG[ARTIFACT_SAVE_TOOL].output_model.model_validate(data)
        except ValidationError as exc:
            raise ToolFailure(f"{ARTIFACT_SAVE_TOOL} returned a bad payload") from exc
        await self._events.emit(
            HarnessEvent(
                kind=EventKind.ARTIFACT_SAVED,
                user_id=ctx.user_id,
                run_id=ctx.run_id,
                thread_id=ctx.thread_id,
                at=self._clock.now(),
                payload=ref.model_dump(mode="json"),
            )
        )
        return data


def with_artifact_events(
    handlers: dict[str, ToolHandler], events: EventSink, clock: Clock
) -> dict[str, ToolHandler]:
    """Returns the handlers with artifacts.save wrapped so it announces what it saved."""
    wrapped = dict(handlers)
    inner = wrapped.get(ARTIFACT_SAVE_TOOL)
    if inner is not None:
        wrapped[ARTIFACT_SAVE_TOOL] = EventingToolHandler(inner, events, clock)
    return wrapped
