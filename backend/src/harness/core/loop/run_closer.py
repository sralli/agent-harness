"""End a run early (limits, retries) with a closing step that lists every saved output."""

from __future__ import annotations

from uuid import UUID

from harness.core.loop.deps import LoopDeps, ref_of
from harness.core.loop.state import LoopState, LoopUpdate, Outcome
from harness.domain.loop import AgentManifest
from harness.domain.records import StepRecord
from harness.domain.types import StepStatus


class RunCloser:
    def __init__(self, deps: LoopDeps, manifest: AgentManifest) -> None:
        self._d = deps
        self._m = manifest

    async def close(
        self, state: LoopState, outcome: Outcome, reason: str, change: LoopUpdate | None = None
    ) -> LoopUpdate:
        """`change` holds this turn's updates, which are not in `state` yet."""
        change = change or {}
        n = change.get("step_n", state.get("step_n", 0))
        refs = list(dict.fromkeys(change.get("refs", state.get("refs", []))))
        index = min(change.get("phase_index", state.get("phase_index", 0)), len(self._m.phases) - 1)
        now = self._d.clock.now()
        await self._d.steps.append(
            StepRecord(
                step_id=f"{state['run_id']}-s{n}-end",
                run_id=state["run_id"],
                thread_id=state["thread_id"],
                user_id=UUID(state["user_id"]),
                agent=self._m.name,
                phase=self._m.phases[index].name,
                status=StepStatus.PARTIAL if outcome is Outcome.PARTIAL else StepStatus.BLOCKED,
                blocker=reason,
                input_versions=[ref_of(r) for r in refs],
                outputs=[ref_of(r) for r in refs],
                next_action=None,
                mode=self._d.mode,
                started_at=now,
                finished_at=now,
            )
        )
        closed: LoopUpdate = {**change, "outcome": outcome.value, "reason": reason}
        closed.pop("stop", None)
        return closed
