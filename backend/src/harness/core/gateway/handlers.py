"""What the door needs from the outside: tool handlers and a place to save fetched sources."""

from __future__ import annotations

from typing import Any, Protocol

from harness.domain.context import StepContext
from harness.domain.records import SourceRecord


class ToolHandler(Protocol):
    """Runs one tool. Raises ToolFailure or ToolTimeout; the door turns them into results."""

    async def __call__(
        self, ctx: StepContext, args: dict[str, Any]
    ) -> dict[str, Any]:  # Any: JSON payload
        ...


class SourceSink(Protocol):
    """Saves a fetched page as a source. Same source_id twice is a no-op."""

    async def save(self, record: SourceRecord) -> None: ...
