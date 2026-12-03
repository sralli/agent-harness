"""An EventSink that holds harness events until the stream drains them for the run."""

from __future__ import annotations

from harness.domain.results import HarnessEvent


class RunEventBuffer:
    def __init__(self) -> None:
        self._by_run: dict[str, list[HarnessEvent]] = {}

    async def emit(self, event: HarnessEvent) -> None:
        self._by_run.setdefault(event.run_id, []).append(event)

    def take(self, run_id: str) -> list[HarnessEvent]:
        return self._by_run.pop(run_id, [])
