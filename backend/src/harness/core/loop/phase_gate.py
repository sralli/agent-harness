"""Run a phase's gate. Only the gate's own answer moves a phase on; user text never reaches it."""

from __future__ import annotations

from harness_sdk.gates import ArtifactView, StepView

from harness.core.loop.deps import LoopDeps, ref_of
from harness.core.loop.state import LoopState, LoopUpdate, Outcome
from harness.domain.context import StepContext
from harness.domain.loop import AgentManifest, GateInput, GateStatus
from harness.domain.records import StepRecord
from harness.domain.types import ArtifactStatus, StepStatus


class PhaseGate:
    def __init__(self, deps: LoopDeps, manifest: AgentManifest) -> None:
        self._d = deps
        self._m = manifest

    async def finish(
        self, state: LoopState, ctx: StepContext, base: StepRecord
    ) -> tuple[StepRecord, LoopUpdate]:
        index = state.get("phase_index", 0)
        phase = self._m.phases[index]
        result = self._d.gates.gate(self._m.name, phase.gate)(await self._input(state, ctx))
        if result.status is GateStatus.PASSED:
            last = index + 1 >= len(self._m.phases)
            update: LoopUpdate = {
                "phase_index": index + 1,
                "done_skills": [],
                "spawned": False,
                "pending": None,
            }
            if last:
                update["outcome"] = Outcome.DONE.value
            nxt = None if last else self._m.phases[index + 1].name
            return base.model_copy(update={"status": StepStatus.DONE, "next_action": nxt}), update
        partial = result.status is GateStatus.PARTIAL
        reason = result.reason or f"gate {phase.gate} did not pass"
        record = base.model_copy(
            update={
                "status": StepStatus.PARTIAL if partial else StepStatus.BLOCKED,
                "blocker": reason,
                "next_action": None,
            }
        )
        outcome = Outcome.PARTIAL if partial else Outcome.BLOCKED
        return record, {"outcome": outcome.value, "reason": reason, "gate": phase.gate}

    async def note(self, state: LoopState, ctx: StepContext) -> str:
        """What the step's phase gate says about the work so far. Information only: it moves
        nothing, and a gate may stay blocked until the phase's later skills have run."""
        phase = next((p for p in self._m.phases if p.name == ctx.phase), None)
        if phase is None:
            return ""
        result = self._d.gates.gate(self._m.name, phase.gate)(await self._input(state, ctx))
        return result.reason or result.status.value

    async def _input(self, state: LoopState, ctx: StepContext) -> GateInput:
        records = await self._d.steps.list_for_run(ctx.user_id, ctx.run_id)
        views = [
            StepView(phase=r.phase, status=r.status.value, outputs=[str(o) for o in r.outputs])
            for r in records
            if r.phase == ctx.phase
        ]
        artifacts: list[ArtifactView] = []
        for text in dict.fromkeys(state.get("refs", [])):
            ref = ref_of(text)
            rec = await self._d.artifacts.get(ctx.user_id, ref.id, ref.version)
            if rec is not None:
                artifacts.append(
                    ArtifactView(
                        artifact_id=rec.artifact_id,
                        version=rec.version,
                        kind=rec.kind,
                        current=rec.status is ArtifactStatus.CURRENT,
                        content=rec.content,
                    )
                )
        return GateInput(phase=ctx.phase, steps=views, artifacts=artifacts)
