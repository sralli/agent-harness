"""One turn of the parent loop: write the step, ask the model, do exactly one action."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from harness_sdk.gates import ArtifactView, StepView
from langgraph.types import interrupt
from pydantic import BaseModel

from harness.core.loop.gates import GateProvider
from harness.core.loop.state import (
    MAX_MODEL_TURNS,
    MAX_RETRIES,
    STEP_SECONDS,
    LoopState,
    LoopUpdate,
    Outcome,
)
from harness.core.skills import SkillResolver
from harness.domain.context import StepContext
from harness.domain.decisions import NextActionDecision
from harness.domain.errors import HarnessError
from harness.domain.loop import (
    AgentManifest,
    AskUser,
    FinishPhase,
    GateInput,
    GateStatus,
    RunCode,
    RunSkill,
    SpawnChecks,
    SubagentBrief,
)
from harness.domain.records import CodeRunRecord, StepRecord
from harness.domain.results import CodeRunResult, HarnessEvent, Limits, ModelInputs
from harness.domain.types import (
    CodeRunStatus,
    EventKind,
    Purpose,
    StepStatus,
    VersionRef,
)
from harness.ports import (
    ArtifactStore,
    Clock,
    CodeRunStore,
    EventSink,
    ModelPort,
    SandboxPort,
    StepStore,
)


class SubagentRunner(Protocol):
    """Runs read-only sub-agents for `spawn_checks` (WP15)."""

    async def run(self, ctx: StepContext, briefs: list[SubagentBrief]) -> list[VersionRef]: ...


@dataclass(frozen=True)
class LoopDeps:
    model: ModelPort
    sandbox: SandboxPort
    resolver: SkillResolver
    steps: StepStore
    code_runs: CodeRunStore
    artifacts: ArtifactStore
    events: EventSink
    clock: Clock
    gates: GateProvider
    phase_skills: Mapping[str, Mapping[str, tuple[str, ...]]]
    subagents: SubagentRunner | None = None


def _refs(calls: CodeRunResult) -> list[str]:
    out: list[str] = []
    for call in calls.calls:
        data = call.result.data
        if "artifact_id" in data and "version" in data:
            out.append(f"{data['artifact_id']}@{int(data['version'])}")
    return out


class _Ask(BaseModel):
    question: str
    options: list[str] = []  # noqa: RUF012


def _question(result: str | None) -> dict[str, Any] | None:  # Any: JSON question
    """A skill that needs the user answers `{"question": ..., "options": [...]}`."""
    if not result:
        return None
    try:
        ask = _Ask.model_validate_json(result)
    except ValueError:
        return None
    return {"question": ask.question, "options": ask.options}


def _ref(text: str) -> VersionRef:
    ident, _, version = text.rpartition("@")
    return VersionRef(id=ident, version=int(version))


class TurnRunner:
    def __init__(self, deps: LoopDeps, manifest: AgentManifest) -> None:
        self._d = deps
        self._m = manifest

    async def turn(self, state: LoopState) -> LoopUpdate:
        """Run one turn and return the state changes. Nothing here raises for expected failures."""
        user = UUID(state["user_id"])
        n = state.get("step_n", 0)
        phase = self._m.phases[state.get("phase_index", 0)]
        refs = list(state.get("refs", []))
        used_calls = state.get("tool_calls", 0)
        if state.get("model_turns", 0) >= MAX_MODEL_TURNS:
            return await self._end(state, Outcome.PARTIAL, "model turn limit reached")
        if used_calls >= self._m.limits.max_sdk_calls:
            return await self._end(state, Outcome.PARTIAL, "tool call limit reached")
        step_id = f"{state['run_id']}-s{n}"
        history = await self._d.steps.history(user, step_id)
        attempt = history[-1].attempt if history else state.get("retries", 0) + 1
        ctx = StepContext(
            user_id=user,
            run_id=state["run_id"],
            thread_id=state["thread_id"],
            step_id=step_id,
            agent=self._m.name,
            phase=phase.name,
            attempt=attempt,
        )
        started = history[0].started_at if history else self._d.clock.now()
        base = StepRecord(
            step_id=step_id,
            run_id=ctx.run_id,
            thread_id=ctx.thread_id,
            user_id=user,
            agent=ctx.agent,
            phase=phase.name,
            status=StepStatus.RUNNING,
            input_versions=[_ref(r) for r in refs],
            attempt=attempt,
            started_at=started,
        )
        await self._d.steps.append(base)  # before
        skills = self._d.phase_skills.get(self._m.name, {}).get(phase.name, ())
        decision = await self._d.model.decide(
            Purpose.NEXT_ACTION,
            ModelInputs(
                facts={
                    "phase": phase.name,
                    "skills": [s for s in skills if s in self._m.skills],
                    "done_skills": state.get("done_skills", []),
                    "spawned": state.get("spawned", False),
                    "pending_question": state.get("pending"),
                },
                instructions="Pick exactly one action for this turn.",
            ),
            NextActionDecision,
            ctx,
        )
        change: LoopUpdate = {"step_n": n + 1, "model_turns": state.get("model_turns", 0) + 1}
        action = decision.action
        update: LoopUpdate
        record: StepRecord
        match action:
            case RunSkill(skill=name):
                if name not in skills:
                    record = base.model_copy(
                        update={
                            "status": StepStatus.FAILED,
                            "blocker": f"skill {name!r} is not part of phase {phase.name!r}",
                            "next_action": "run_skill",
                        }
                    )
                    update = {}
                else:
                    record, update = await self._run_code(state, ctx, base, name, None)
            case RunCode(code=code, sdk_modules=modules):
                record, update = await self._run_code(state, ctx, base, None, (code, modules))
            case SpawnChecks(briefs=briefs):
                record, update = await self._spawn(ctx, base, briefs)
            case AskUser(question=question, options=options):
                record = base.model_copy(
                    update={"status": StepStatus.WAITING, "next_action": "ask_user"}
                )
                update = {"pending": {"question": question, "options": options}}
            case FinishPhase():
                record, update = await self._finish_phase(state, ctx, base)
        record = record.model_copy(
            update={
                "finished_at": None if record.status is StepStatus.WAITING else self._d.clock.now()
            }
        )
        await self._d.steps.append(record)  # after
        merged: LoopUpdate = {**change, **update}
        pending = merged.get("pending")
        if pending:
            merged["waiting_step"] = await self._wait(ctx, record, pending)
        if record.status is StepStatus.FAILED and "outcome" not in merged:
            retries = state.get("retries", 0) + 1
            merged["retries"] = retries
            if retries > MAX_RETRIES:
                return await self._end(
                    {**state, **merged},
                    Outcome.PARTIAL,
                    record.blocker or "failed after retries",
                    merged,
                )
        return merged

    async def _wait(
        self, ctx: StepContext, record: StepRecord, pending: dict[str, Any]
    ) -> str:  # Any: JSON question
        """The step that stands for the unanswered question. An ask_user turn is that step."""
        if record.status is StepStatus.WAITING:
            return record.step_id
        waiting = record.model_copy(
            update={
                "step_id": f"{record.step_id}-ask",
                "status": StepStatus.WAITING,
                "blocker": str(pending["question"]),
                "skill": None,
                "code_hash": None,
                "outputs": [],
                "next_action": "ask_user",
                "finished_at": None,
            }
        )
        await self._d.steps.append(waiting)
        return waiting.step_id

    async def answer(self, state: LoopState) -> LoopUpdate:
        """Pause on the pending question and, once answered, close its WAITING step."""
        pending = state.get("pending")
        assert pending is not None
        reply = interrupt(pending)  # on resume LangGraph re-runs this node; nothing above writes
        step_id = state.get("waiting_step")
        if step_id is not None:
            user = UUID(state["user_id"])
            last = (await self._d.steps.history(user, step_id))[-1]
            await self._d.steps.append(
                last.model_copy(
                    update={
                        "status": StepStatus.DONE,
                        "blocker": None,
                        "next_action": "decide",
                        "finished_at": self._d.clock.now(),
                    }
                )
            )
        return {"answers": [*state.get("answers", []), str(reply)], "pending": None}

    async def _run_code(
        self,
        state: LoopState,
        ctx: StepContext,
        base: StepRecord,
        skill_name: str | None,
        glue: tuple[str, list[str]] | None,
    ) -> tuple[StepRecord, LoopUpdate]:
        left = self._m.limits.max_sdk_calls - state.get("tool_calls", 0)
        limits = Limits(
            cpu_seconds=self._m.limits.cpu_seconds,
            memory_mb=self._m.limits.memory_mb,
            wall_seconds=min(self._m.limits.wall_seconds, STEP_SECONDS),
            max_sdk_calls=left,
        )
        try:
            if skill_name is not None:
                resolved = self._d.resolver.resolve(self._m.name, skill_name)
                code, modules, tools, ref = (
                    resolved.skill.script,
                    ["harness_sdk"],
                    resolved.allowed_tools,
                    resolved.ref,
                )
            else:
                assert glue is not None
                code, modules = glue
                tools, ref = tuple(self._m.tools), None
        except HarnessError as err:
            return base.model_copy(
                update={
                    "status": StepStatus.FAILED,
                    "blocker": str(err),
                    "next_action": "run_skill",
                }
            ), {}
        await self._emit(ctx, EventKind.CODE_STARTED, {"skill": ref})
        out = await self._d.sandbox.run(ctx, code, modules, limits, tools)
        await self._d.code_runs.save(
            CodeRunRecord(
                code_hash=out.code_hash,
                step_id=ctx.step_id,
                run_id=ctx.run_id,
                user_id=ctx.user_id,
                code=code,
                status=out.status,
                calls=[c.model_dump(mode="json") for c in out.calls],
                result=out.result,
                error=out.error,
                created_at=self._d.clock.now(),
            )
        )
        await self._emit(ctx, EventKind.CODE_FINISHED, {"status": out.status.value})
        new_refs = _refs(out)  # saved even when the run stopped early
        update: LoopUpdate = {
            "tool_calls": state.get("tool_calls", 0) + len(out.calls),
            "refs": [*state.get("refs", []), *new_refs],
        }
        common: dict[str, Any] = {  # Any: model_copy field updates
            "skill": ref,
            "code_hash": out.code_hash,
            "outputs": [_ref(r) for r in new_refs],
        }
        if out.status is CodeRunStatus.OK:
            if skill_name is not None:
                update["done_skills"] = [*state.get("done_skills", []), skill_name]
            update["retries"] = 0
            question = _question(out.result)
            if question:
                update["pending"] = question
            return base.model_copy(
                update={**common, "status": StepStatus.DONE, "next_action": "decide"}
            ), update
        reason = out.error or out.status.value
        if out.status is CodeRunStatus.LIMIT_EXCEEDED:
            record = base.model_copy(
                update={**common, "status": StepStatus.PARTIAL, "blocker": reason}
            )
            return record, {
                **update,
                "outcome": Outcome.PARTIAL.value,
                "reason": f"limit exceeded: {reason}",
            }
        record = base.model_copy(
            update={
                **common,
                "status": StepStatus.FAILED,
                "blocker": reason,
                "next_action": "retry",
            }
        )
        return record, update

    async def _spawn(
        self, ctx: StepContext, base: StepRecord, briefs: list[SubagentBrief]
    ) -> tuple[StepRecord, LoopUpdate]:
        runner = self._d.subagents
        if runner is None:
            record = base.model_copy(
                update={
                    "status": StepStatus.PARTIAL,
                    "blocker": "sub-agent runner not installed",
                    "next_action": "decide",
                }
            )
            return record, {"spawned": True}
        found = await runner.run(ctx, briefs[:4])
        record = base.model_copy(
            update={"status": StepStatus.DONE, "outputs": found, "next_action": "decide"}
        )
        return record, {"spawned": True}

    async def _finish_phase(
        self, state: LoopState, ctx: StepContext, base: StepRecord
    ) -> tuple[StepRecord, LoopUpdate]:
        """Run the gate. Nothing but the gate's own answer moves the phase on."""
        index = state.get("phase_index", 0)
        phase = self._m.phases[index]
        result = self._d.gates.gate(self._m.name, phase.gate)(await self._gate_input(state, ctx))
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
            return base.model_copy(
                update={
                    "status": StepStatus.DONE,
                    "next_action": None if last else self._m.phases[index + 1].name,
                }
            ), update
        outcome = Outcome.PARTIAL if result.status is GateStatus.PARTIAL else Outcome.BLOCKED
        step_status = StepStatus.PARTIAL if outcome is Outcome.PARTIAL else StepStatus.BLOCKED
        reason = result.reason or f"gate {phase.gate} did not pass"
        return base.model_copy(
            update={"status": step_status, "blocker": reason, "next_action": None}
        ), {"outcome": outcome.value, "reason": reason}

    async def _gate_input(self, state: LoopState, ctx: StepContext) -> GateInput:
        records = await self._d.steps.list_for_run(ctx.user_id, ctx.run_id)
        latest: dict[str, StepRecord] = {}
        for rec in records:
            latest[rec.step_id] = rec
        views = [
            StepView(
                phase=r.phase,
                status=r.status.value,
                outputs=[str(o) for o in r.outputs],
            )
            for r in latest.values()
            if r.phase == ctx.phase
        ]
        arts: list[ArtifactView] = []
        for text in dict.fromkeys(state.get("refs", [])):
            ref = _ref(text)
            rec = await self._d.artifacts.get(ctx.user_id, ref.id, ref.version)
            if rec is not None:
                arts.append(
                    ArtifactView(
                        artifact_id=rec.artifact_id,
                        version=rec.version,
                        kind=rec.kind,
                        current=rec.status.value == "current",
                    )
                )
        return GateInput(phase=ctx.phase, steps=views, artifacts=arts)

    async def _end(
        self, state: LoopState, outcome: Outcome, reason: str, merged: LoopUpdate | None = None
    ) -> LoopUpdate:
        """Close the run with a final step that lists every output saved so far."""
        change = merged or {}
        n = change.get("step_n", state.get("step_n", 0))
        refs = list(dict.fromkeys(change.get("refs", state.get("refs", []))))
        index = min(change.get("phase_index", state.get("phase_index", 0)), len(self._m.phases) - 1)
        now = self._d.clock.now()
        status = StepStatus.PARTIAL if outcome is Outcome.PARTIAL else StepStatus.BLOCKED
        await self._d.steps.append(
            StepRecord(
                step_id=f"{state['run_id']}-s{n}-end",
                run_id=state["run_id"],
                thread_id=state["thread_id"],
                user_id=UUID(state["user_id"]),
                agent=self._m.name,
                phase=self._m.phases[index].name,
                status=status,
                blocker=reason,
                input_versions=[_ref(r) for r in refs],
                outputs=[_ref(r) for r in refs],
                next_action=None,
                started_at=now,
                finished_at=now,
            )
        )
        return {**change, "outcome": outcome.value, "reason": reason}

    async def _emit(
        self, ctx: StepContext, kind: EventKind, payload: dict[str, Any]
    ) -> None:  # Any: JSON
        await self._d.events.emit(
            HarnessEvent(
                kind=kind,
                user_id=ctx.user_id,
                run_id=ctx.run_id,
                thread_id=ctx.thread_id,
                at=self._d.clock.now(),
                payload=payload,
            )
        )
