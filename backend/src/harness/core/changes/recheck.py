"""Start a recheck run through the parent loop."""

from __future__ import annotations

from uuid import UUID

from harness.core.changes.ports import LoopStarter
from harness.domain.types import VersionRef
from harness.ports import IdFactory


class LoopRecheckStarter:
    def __init__(self, loop: LoopStarter, ids: IdFactory) -> None:
        self._loop = loop
        self._ids = ids

    async def start(
        self, user_id: UUID, thread_id: str, reason: str, stale: list[VersionRef]
    ) -> str:
        run_id = self._ids.new_id("run")
        names = ", ".join(str(r) for r in stale)
        await self._loop.start(
            user_id, thread_id, run_id, f"Recheck after a change: {reason}. Stale: {names}"
        )
        return run_id
