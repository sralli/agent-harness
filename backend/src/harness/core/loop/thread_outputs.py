"""What the steps of one chat thread saved: the scope of records a check may read."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from harness.domain.types import VersionRef
from harness.ports import RunStore, StepStore


class OutputScope(Protocol):
    async def refs(self, user_id: UUID, thread_id: str) -> list[VersionRef]:
        """The versions this chat thread's steps saved."""
        ...


class ThreadOutputs:
    def __init__(self, runs: RunStore, steps: StepStore) -> None:
        self._runs = runs
        self._steps = steps

    async def refs(self, user_id: UUID, thread_id: str) -> list[VersionRef]:
        """Every version a finished step of this thread named as an output, oldest first."""
        out: list[VersionRef] = []
        for run in await self._runs.list_for_thread(user_id, thread_id):
            for step in await self._steps.list_for_run(user_id, run.run_id):
                out.extend(step.outputs)
        return list(dict.fromkeys(out))
