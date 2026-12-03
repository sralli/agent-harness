"""The spine's thin end-to-end path.

message -> route -> pick skill -> run skill as code in the sandbox -> one SDK call -> one artifact
-> StepRecords. A checkpoint is saved after every step, so a restarted process resumes at the
step that was interrupted. Steps have stable ids and tool call keys are stable, so redoing an
interrupted step never writes a second artifact.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from harness.domain.context import StepContext
from harness.domain.records import CheckpointRecord, StepRecord
from harness.domain.results import Limits, ModelInputs
from harness.domain.types import Purpose, StepStatus
from harness.ports import CheckpointStore, ModelPort, SandboxPort, SkillsPort, StepStore

Hook = Callable[[str], None]
"""Called at named points. Tests and the demo use it to kill the process mid-run."""

STEPS = ("route", "choose", "run_skill", "finish")


class RouteDecision(BaseModel):
    agent: Literal["research", "patent"]


class ActionDecision(BaseModel):
    action: Literal["run_skill", "finish"]
    skill: str | None = None


def _noop(_point: str) -> None:
    return None


class ThinPath:
    def __init__(
        self,
        model: ModelPort,
        sandbox: SandboxPort,
        skills: SkillsPort,
        steps: StepStore,
        checkpoints: CheckpointStore,
        hook: Hook = _noop,
    ) -> None:
        self._model = model
        self._sandbox = sandbox
        self._skills = skills
        self._steps = steps
        self._checkpoints = checkpoints
        self._hook = hook

    async def run(self, user_id: str, run_id: str, message: str) -> list[StepRecord]:
        """Start a run, or resume it from its checkpoint when one exists."""
        saved = await self._checkpoints.load(user_id, run_id)
        state: dict[str, object] = dict(saved.state) if saved else {"message": message}
        for index in range(saved.next_index if saved else 0, len(STEPS)):
            await self._step(user_id, run_id, index, state)
            await self._checkpoints.save(
                CheckpointRecord(run_id=run_id, user_id=user_id, next_index=index + 1, state=state)
            )
            self._hook(f"checkpoint:{STEPS[index]}")
        return await self._steps.list_for_run(user_id, run_id)

    async def _step(self, user_id: str, run_id: str, index: int, state: dict[str, object]) -> None:
        name = STEPS[index]
        step_id = f"{run_id}-s{index}"
        previous = [
            s for s in await self._steps.list_for_run(user_id, run_id) if s.step_id == step_id
        ]
        attempt = previous[0].attempt + 1 if previous else 1
        agent = str(state.get("agent", "research"))
        ctx = StepContext(
            user_id=user_id, run_id=run_id, step_id=step_id, agent=agent, attempt=attempt
        )
        record = StepRecord(
            step_id=step_id,
            run_id=run_id,
            user_id=user_id,
            agent=agent,
            phase=name,
            status=StepStatus.RUNNING,
            attempt=attempt,
            next_action=name,
        )
        await self._steps.upsert(record)
        outputs = await self._do(ctx, name, state)
        self._hook(f"after_work:{name}")
        nxt = STEPS[index + 1] if index + 1 < len(STEPS) else None
        await self._steps.upsert(
            record.model_copy(
                update={
                    "status": StepStatus.DONE,
                    "outputs": outputs,
                    "next_action": nxt,
                    "skill": state.get("skill") if name == "run_skill" else None,
                }
            )
        )

    async def _do(self, ctx: StepContext, name: str, state: dict[str, object]) -> list[str]:
        if name == "route":
            route = await self._model.decide(
                Purpose.ROUTE,
                ModelInputs(facts={"message": state["message"]}),
                RouteDecision,
                ctx,
            )
            state["agent"] = route.agent
        elif name == "choose":
            index = [s.name for s in self._skills.index(str(state["agent"]))]
            action = await self._model.decide(
                Purpose.NEXT_ACTION, ModelInputs(facts={"skills": index}), ActionDecision, ctx
            )
            state["skill"] = action.skill
        elif name == "run_skill":
            ctx = ctx.model_copy(update={"agent": str(state["agent"])})
            skill = self._skills.load(str(state["skill"]))
            outcome = await self._sandbox.run(ctx, skill.script, ["harness_sdk"], Limits())
            if not outcome.ok:
                raise RuntimeError(outcome.error or "code run failed")
            return [f"artifact:{c.result.data['artifact_id']}" for c in outcome.calls]
        return []
