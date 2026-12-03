"""What boot recovery needs from outside its package."""

from __future__ import annotations

from typing import Protocol

from harness.domain.records import CollectionMember, RunRecord


class FixtureCollections(Protocol):
    def collections(self) -> dict[str, list[CollectionMember]]:
        """Every fixture collection with each member's current hash. Read fresh on each call."""
        ...


class RunResumer(Protocol):
    async def resume(self, run: RunRecord) -> None:
        """Continue a run that crashed mid-step (LangGraph pending tasks, recorded model
        answers reused). Raises if the run cannot continue."""
        ...


class OrphanCleaner(Protocol):
    """The part of `SandboxPort` that boot recovery uses."""

    async def cleanup_orphans(self) -> int:
        """Remove sandbox containers left by a previous process. Returns how many."""
        ...
