"""An EventSink wrapper that stamps the model mode (fake, replay or live) on every event."""

from __future__ import annotations

from harness.domain.results import HarnessEvent
from harness.ports import EventSink


class ModeStamped:
    def __init__(self, inner: EventSink, mode: str) -> None:
        self._inner, self._mode = inner, mode

    async def emit(self, event: HarnessEvent) -> None:
        payload = {**event.payload, "mode": self._mode}
        await self._inner.emit(event.model_copy(update={"payload": payload}))
