"""The spine's thin end-to-end path.

message -> route -> pick skill -> run skill as code in the sandbox -> one SDK call -> one artifact
-> StepRecords. A checkpoint is saved after every step, so a restarted process resumes at the
step that was interrupted. A rerun keeps the same attempt, so model and tool call keys match and
no second artifact is written. Every step event is appended; nothing is overwritten.

THIN PATH ONLY, removed in WP12: the real parent loop (LangGraph) replaces this class.
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from harness.domain.context import StepContext
from harness.domain.decisions import NextActionDecision, RouteDecision
from harness.domain.errors import CodeRunFailed, ManifestInvalid
from harness.domain.loop import FinishPhase, RunSkill
from harness.domain.records import CheckpointRecord, CodeRunRecord, RunRecord, StepRecord
from harness.domain.results import HarnessEvent, Limits, ModelInputs
from harness.domain.tools import CATALOG
from harness.domain.types import (
    CodeRunStatus,
    EventKind,
    Purpose,
    RunStatus,
    StepStatus,
    VersionRef,
)
from harness.ports import (
    CheckpointStore,
    Clock,
    CodeRunStore,
    EventSink,
    ModelPort,
    RunStore,
    SandboxPort,
    SkillsPort,
    StepStore,
)

Hook = Callable[[str], None]
"""Called at named points. Tests and the demo use it to kill the process mid-run."""

STEPS = ("route", "choose", "run_skill", "finish")
ROUTER = "router"  # the agent name of steps that happen before an agent is chosen


def _noop(_point: str) -> None:
    return None


class ThinPath:
    def __init__(
        self,
        model: ModelPort,
        sandbox: SandboxPort,
        skills: SkillsPort,
        steps: StepStore,
        runs: RunStore,
        code_runs: CodeRunStore,
        checkpoints: CheckpointStore,
        events: EventSink,
        clock: Clock,
        hook: Hook = _noop,
    ) -> None:
        self._model = model
        self._sandbox = sandbox
        self._skills = skills
        self._steps = steps
        self._runs = runs
        self._code_runs = code_runs
        self._checkpoints = checkpoints
        self._events = events
        self._clock = clock
        self._hook = hook

    async def run(
        self, user_id: UUID, thread_id: str, run_id: str, message: str
    ) -> list[StepRecord]:
        """Start a run, or resume it from its checkpoint when one exists."""
        now = self._clock.now()
        await self._runs.put(
            RunRecord(
                run_id=run_id,
                thread_id=thread_id,
                user_id=user_id,
                agent=ROUTER,
                status=RunStatus.RUNNING,
                created_at=now,
                updated_at=now,
            )
        )
        await self._runs.set_status(user_id, run_id, RunStatus.RUNNING, now)
        saved = await self._checkpoints.load(user_id, run_id)
        state: dict[str, object] = dict(saved.state) if saved else {"message": message}
        for index in range(saved.next_index if saved else 0, len(STEPS)):
            await self._step(user_id, thread_id, run_id, index, state)
            await self._checkpoints.save(
                CheckpointRecord(run_id=run_id, user_id=user_id, next_index=index + 1, state=state)
            )
            self._hook(f"checkpoint:{STEPS[index]}")
        await self._runs.set_status(user_id, run_id, RunStatus.DONE, self._clock.now())
        return await self._steps.list_for_run(user_id, run_id)

    async def _step(
        self, user_id: UUID, thread_id: str, run_id: str, index: int, state: dict[str, object]
    ) -> None:
        name = STEPS[index]
        step_id = f"{run_id}-s{index}"
        history = await self._steps.history(user_id, step_id)
        attempt = history[-1].attempt if history else 1  # a crash rerun is not a new attempt
        agent = str(state["agent"]) if "agent" in state else ROUTER
        ctx = StepContext(
            user_id=user_id,
            run_id=run_id,
            thread_id=thread_id,
            step_id=step_id,
            agent=agent,
            phase=name,
            attempt=attempt,
        )
        record = StepRecord(
            step_id=step_id,
            run_id=run_id,
            thread_id=thread_id,
            user_id=user_id,
            agent=agent,
            phase=name,
            status=StepStatus.RUNNING,
            attempt=attempt,
            next_action=name,
            started_at=history[0].started_at if history else self._clock.now(),
        )
        await self._steps.append(record)
        outputs, code_hash, skill = await self._do(ctx, name, state)
        self._hook(f"after_work:{name}")
        nxt = STEPS[index + 1] if index + 1 < len(STEPS) else None
        await self._steps.append(
            record.model_copy(
                update={
                    "status": StepStatus.DONE,
                    "outputs": outputs,
                    "next_action": nxt,
                    "skill": skill,
                    "code_hash": code_hash,
                    "finished_at": self._clock.now(),
                }
            )
        )

    async def _do(
        self, ctx: StepContext, name: str, state: dict[str, object]
    ) -> tuple[list[VersionRef], str | None, str | None]:
        if name == "route":
            route = await self._model.decide(
                Purpose.ROUTE,
                ModelInputs(facts={"message": state["message"]}, instructions=""),
                RouteDecision,
                ctx,
            )
            state["agent"] = route.agent
        elif name == "choose":
            index = [s.name for s in self._skills.index(str(state["agent"]))]
            decision = await self._model.decide(
                Purpose.NEXT_ACTION,
                ModelInputs(facts={"skills": index, "phase": name}, instructions=""),
                NextActionDecision,
                ctx,
            )
            match decision.action:
                case RunSkill(skill=skill):
                    state["skill"] = skill
                case FinishPhase():
                    state["skill"] = None
                case other:
                    raise ManifestInvalid(f"the spine cannot run action {other.kind}")
        elif name == "run_skill" and state.get("skill") is not None:
            skill = self._skills.load(str(state["skill"]))
            spec_tools = tuple(t for t in skill.tools if t in CATALOG)
            await self._emit(ctx, EventKind.CODE_STARTED, {"skill": skill.ref})
            outcome = await self._sandbox.run(
                ctx, skill.script, ["harness_sdk"], Limits(), spec_tools
            )
            await self._code_runs.save(
                CodeRunRecord(
                    code_hash=outcome.code_hash,
                    step_id=ctx.step_id,
                    run_id=ctx.run_id,
                    user_id=ctx.user_id,
                    code=skill.script,
                    status=outcome.status,
                    calls=[c.model_dump(mode="json") for c in outcome.calls],
                    result=outcome.result,
                    error=outcome.error,
                    created_at=self._clock.now(),
                )
            )
            await self._emit(ctx, EventKind.CODE_FINISHED, {"status": outcome.status.value})
            if outcome.status is not CodeRunStatus.OK:
                raise CodeRunFailed(outcome.error or outcome.status.value)
            refs = [
                VersionRef(
                    id=str(c.result.data["artifact_id"]), version=int(c.result.data["version"])
                )
                for c in outcome.calls
            ]
            return refs, outcome.code_hash, skill.ref
        return [], None, None

    async def _emit(self, ctx: StepContext, kind: EventKind, payload: dict[str, object]) -> None:
        await self._events.emit(
            HarnessEvent(
                kind=kind,
                user_id=ctx.user_id,
                run_id=ctx.run_id,
                thread_id=ctx.thread_id,
                at=self._clock.now(),
                payload=payload,
            )
        )
