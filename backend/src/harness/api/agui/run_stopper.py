"""What Stop leaves behind: the run marked stopped and its open steps closed, so a reload shows a
run the person ended and not one that crashed."""

from __future__ import annotations

from uuid import UUID

from harness.domain.types import RunStatus, StepStatus
from harness.ports import Clock, RunStore, StepStore

STOPPED_BLOCKER = "stopped by you"


class RunStopper:
    def __init__(self, runs: RunStore, steps: StepStore, clock: Clock) -> None:
        self._runs = runs
        self._steps = steps
        self._clock = clock

    async def stop(self, user_id: UUID, run_id: str) -> None:
        """Mark a run that was still working as stopped and end its running steps. A step that
        waits for a person stays open (its card is still answerable), and a run that already
        finished or paused keeps its status. Safe to call twice."""
        run = await self._runs.get(user_id, run_id)
        if run is not None and run.status is RunStatus.RUNNING:
            await self._runs.set_status(user_id, run_id, RunStatus.STOPPED, self._clock.now())
        for step in await self._steps.list_for_run(user_id, run_id):
            if step.status is StepStatus.RUNNING:
                await self._steps.append(
                    step.model_copy(
                        update={
                            "status": StepStatus.FAILED,
                            "blocker": STOPPED_BLOCKER,
                            "finished_at": self._clock.now(),
                            "seq": None,
                        }
                    )
                )
