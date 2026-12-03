"""What the change tracker needs from outside its package."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from harness.domain.records import RunRecord
from harness.domain.types import VersionRef


class WorkIndex(Protocol):
    """Finds whose work to look at. System-wide, used only by boot recovery and the tracker."""

    async def user_ids(self) -> list[UUID]: ...

    async def runs_for_user(self, user_id: UUID) -> list[RunRecord]: ...


class RecheckStarter(Protocol):
    async def start(
        self, user_id: UUID, thread_id: str, reason: str, stale: list[VersionRef]
    ) -> str:
        """Start a run that rechecks the stale work in one thread. Returns its run id."""
        ...


class LoopStarter(Protocol):
    async def start(self, user_id: UUID, thread_id: str, run_id: str, message: str) -> object: ...
