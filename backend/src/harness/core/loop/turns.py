"""One turn of the parent loop: write the step, ask the model, do exactly one action."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from langgraph.types import interrupt

from harness.core.loop.code_step import CodeStep
from harness.core.loop.deps import LoopDeps, ref_of
from harness.core.loop.phase_gate import PhaseGate
from harness.core.loop.run_closer import RunCloser
from harness.core.loop.state import MAX_MODEL_TURNS, MAX_RETRIES, LoopState, LoopUpdate, Outcome
from harness.domain.context import StepContext
from harness.domain.decisions import NextActionDecision
from harness.domain.loop import (
    AgentManifest,
    AskUser,
    FinishPhase,
    RunCode,
    RunSkill,
    SpawnChecks,
    SubagentBrief,
)
from harness.domain.records import StepRecord
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose, StepStatus


class TurnRunner:
    def __init__(self, deps: LoopDeps, manifest: AgentManifest) -> None:
        self._d = deps
        self._m = manifest
        self._code = CodeStep(deps, manifest)
        self._gate = PhaseGate(deps, manifest)
        self._closer = RunCloser(deps, manifest)

    async def turn(self, state: LoopState) -> LoopUpdate:
        """Run one turn and return the state changes. Nothing here raises for expected failures."""
        if state.get("model_turns", 0) >= MAX_MODEL_TURNS:
            return await self._closer.close(state, Outcome.PARTIAL, "model turn limit reached")
        if state.get("tool_calls", 0) >= self._m.limits.max_sdk_calls:
            return await self._closer.close(state, Outcome.PARTIAL, "tool call limit reached")
        user, n = UUID(state["user_id"]), state.get("step_n", 0)
        phase = self._m.phases[state.get("phase_index", 0)]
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
        base = StepRecord(
            step_id=step_id,
            run_id=ctx.run_id,
            thread_id=ctx.thread_id,
            user_id=user,
            agent=ctx.agent,
            phase=phase.name,
            status=StepStatus.RUNNING,
            input_versions=[ref_of(r) for r in state.get("refs", [])],
            attempt=attempt,
            started_at=history[0].started_at if history else self._d.clock.now(),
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
                    "answers": state.get("qa", []),  # what the user said to each question
                },
                instructions="Pick exactly one action for this turn.",
            ),
            NextActionDecision,
            ctx,
        )
        record, update = await self._act(state, ctx, base, decision.action, skills)
        done = StepStatus.WAITING if record.status is StepStatus.WAITING else None
        record = record.model_copy(update={"finished_at": None if done else self._d.clock.now()})
        await self._d.steps.append(record)  # after
        merged: LoopUpdate = {
            "step_n": n + 1,
            "model_turns": state.get("model_turns", 0) + 1,
            **update,
        }
        pending = merged.get("pending")
        if pending:
            merged["waiting_step"] = await self._wait(record, pending)
        stop = merged.get("stop")
        if stop:
            return await self._closer.close(state, Outcome.PARTIAL, stop, merged)
        if record.status is StepStatus.FAILED and "outcome" not in merged:
            merged["retries"] = state.get("retries", 0) + 1
            if merged["retries"] > MAX_RETRIES:
                reason = record.blocker or "failed after retries"
                return await self._closer.close(state, Outcome.PARTIAL, reason, merged)
        return merged

    async def _act(
        self,
        state: LoopState,
        ctx: StepContext,
        base: StepRecord,
        action: object,
        skills: tuple[str, ...],
    ) -> tuple[StepRecord, LoopUpdate]:
        match action:
            case RunSkill(skill=name) if name in skills:
                return await self._code.run(state, ctx, base, name, None)
            case RunSkill(skill=name):
                blocker = f"skill {name!r} is not part of phase {ctx.phase!r}"
                failed = base.model_copy(
                    update={"status": StepStatus.FAILED, "blocker": blocker, "next_action": "retry"}
                )
                return failed, {}
            case RunCode(code=code, sdk_modules=modules):
                return await self._code.run(state, ctx, base, None, (code, modules))
            case SpawnChecks(briefs=briefs):
                return await self._spawn(ctx, base, briefs)
            case AskUser(question=question, options=options):
                waiting = base.model_copy(
                    update={"status": StepStatus.WAITING, "next_action": "ask_user"}
                )
                return waiting, {"pending": {"question": question, "options": options}}
            case FinishPhase():
                return await self._gate.finish(state, ctx, base)
            case _:
                raise TypeError(f"unknown turn action {action!r}")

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

    async def _wait(self, record: StepRecord, pending: dict[str, Any]) -> str:  # Any: JSON question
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
        reply = str(
            interrupt(pending)
        )  # on resume LangGraph re-runs this node; nothing above writes
        step_id = state.get("waiting_step")
        if step_id is not None:
            last = (await self._d.steps.history(UUID(state["user_id"]), step_id))[-1]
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
        qa = [*state.get("qa", []), {"question": str(pending["question"]), "answer": reply}]
        return {"answers": [*state.get("answers", []), reply], "qa": qa, "pending": None}
