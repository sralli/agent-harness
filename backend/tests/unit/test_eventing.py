"""INT: artifact.saved is announced when a save really ran, and only then."""

from typing import Any

import pytest
from tests.support import make_ctx

from harness.adapters.memory import MemoryEventSink, SystemClock
from harness.api.wiring import build
from harness.core.gateway import EventingToolHandler
from harness.domain.context import StepContext
from harness.domain.errors import ToolFailure
from harness.domain.types import EventKind, ToolOutcome

SAVE = {"kind": "matrix", "content": "one"}


def saved(events: MemoryEventSink) -> list[Any]:  # Any: HarnessEvent payload is JSON
    return [e for e in events.events if e.kind is EventKind.ARTIFACT_SAVED]


async def test_save_emits_one_event_and_a_replay_stays_silent() -> None:
    wired = build(None)
    ctx = make_ctx(agent="patent", call_site={"code_hash": "h", "position": 0})
    first = await wired.gateway.call(ctx, "artifacts.save", SAVE)
    again = await wired.gateway.call(ctx, "artifacts.save", SAVE)
    assert first.outcome is again.outcome is ToolOutcome.OK
    events = saved(wired.events)
    assert len(events) == 1
    assert events[0].payload == {
        "artifact_id": first.data["artifact_id"],
        "version": first.data["version"],
    }


async def test_denied_save_emits_nothing() -> None:
    wired = build(None)
    res = await wired.gateway.call(make_ctx(read_only=True), "artifacts.save", SAVE)
    assert res.outcome is ToolOutcome.DENIED
    assert saved(wired.events) == []


async def test_another_tool_ok_emits_nothing() -> None:
    wired = build(None)
    res = await wired.gateway.call(make_ctx(agent="patent"), "docs.list", {"query": "calibration"})
    assert res.outcome is ToolOutcome.OK
    assert saved(wired.events) == []


class Fixed:
    def __init__(self, data: dict[str, Any] | None) -> None:  # Any: JSON payload
        self.data = data

    async def __call__(
        self, ctx: StepContext, args: dict[str, Any]
    ) -> dict[str, Any]:  # Any: JSON payload
        if self.data is None:
            raise ToolFailure("save failed")
        return self.data


@pytest.mark.parametrize(
    "data", [None, {}, {"artifact_id": "a1"}, {"artifact_id": "a", "version": "x"}]
)
async def test_failed_or_malformed_save_raises_a_typed_error_and_emits_nothing(
    data: dict[str, Any] | None,  # Any: JSON payload
) -> None:
    events = MemoryEventSink()
    handler = EventingToolHandler(Fixed(data), events, SystemClock())
    with pytest.raises(ToolFailure):
        await handler(make_ctx(agent="patent"), SAVE)
    assert events.events == []
