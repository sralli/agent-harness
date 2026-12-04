"""One turn of the parent loop: write the step, ask the model, do exactly one action."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from langgraph.types import interrupt

from harness.core.approvals import Decision
from harness.core.loop.deps import LoopDeps, ref_of
from harness.core.loop.phase_gate import PhaseGate
from harness.core.loop.run_closer import RunCloser
from harness.core.loop.state import MAX_MODEL_TURNS, MAX_RETRIES, LoopState, LoopUpdate, Outcome
from harness.core.loop.steps import step_runner
from harness.domain.context import StepContext
from harness.domain.decisions import NextActionDecision
from harness.domain.errors import ApprovalMismatch, MissingSetting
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
from harness.domain.types import ApprovalStatus, ExecutionMode, Purpose, StepStatus

_RULES = (
    "Pick exactly one action for this turn. Rules: while a skill listed in `skills` is not in "
    "`done_skills`, run the next one (run_skill). Use ask_user only when `pending_question` is set "
    "or a person's decision is required; never ask about something a listed skill produces. "
    "Use finish_phase only when every listed skill is done; a gate decides whether the phase "
    "really ends. Do not repeat a skill that is done."
)


def _instructions(manifest: AgentManifest, phase: str) -> str:
    """What the live model is told each turn: the agent's own instructions, the phase, the rules."""
    return f"{manifest.instructions}\n\nCurrent phase: {phase}.\n{_RULES}"


class TurnRunner:
    def __init__(self, deps: LoopDeps, manifest: AgentManifest) -> None:
        self._d = deps
        self._m = manifest
        self._code = step_runner(deps, manifest)
        self._gate = PhaseGate(deps, manifest)
        self._closer = RunCloser(deps, manifest)

    async def turn(self, state: LoopState) -> LoopUpdate:
        """Run one turn and return the state changes. Nothing here raises for expected failures."""
        if state.get("model_turns", 0) >= MAX_MODEL_TURNS:
            return await self._closer.close(state, Outcome.PARTIAL, "model turn limit reached")
        if (
            state.get("tool_calls", 0)
            >= self._m.limits_for(self._d.mode is ExecutionMode.TOOLS).max_sdk_calls
        ):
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
            mode=self._d.mode,
            input_versions=[ref_of(r) for r in state.get("refs", [])],
            attempt=attempt,
            started_at=history[0].started_at if history else self._d.clock.now(),
        )
        await self._d.steps.append(base)  # before
        skills = self._d.phase_skills.get(self._m.name, {}).get(phase.name, phase.skills)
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
                instructions=_instructions(self._m, phase.name),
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
                # the question is the blocker: OpenQuestions finds an open question by it, so
                # without it the person's answer was taken as a new message after the pause
                waiting = base.model_copy(
                    update={
                        "status": StepStatus.WAITING,
                        "next_action": "ask_user",
                        "blocker": question,
                    }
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
                # a question for the person to answer in the chat, or an approval card
                "next_action": "await_approval" if pending.get("approval") else "ask_user",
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
        user = UUID(state["user_id"])
        blocker: str | None = None
        approval = pending.get("approval")
        if approval is not None:
            verdict = reply.strip().lower()
            if verdict not in ("approve", "reject"):
                return {}  # not a decision: the question stays pending and is asked again
            blocker = await self._decide(user, approval, verdict)
        step_id = state.get("waiting_step")
        if step_id is not None:
            last = (await self._d.steps.history(user, step_id))[-1]
            status = StepStatus.BLOCKED if blocker else StepStatus.DONE
            await self._d.steps.append(
                last.model_copy(
                    update={
                        "status": status,
                        "blocker": blocker,
                        "next_action": "decide",
                        "finished_at": self._d.clock.now(),
                    }
                )
            )
        qa = [*state.get("qa", []), {"question": str(pending["question"]), "answer": reply}]
        update: LoopUpdate = {
            "answers": [*state.get("answers", []), reply],
            "qa": qa,
            "pending": None,
        }
        queue = list(state.get("approval_queue", []))
        if queue:  # the same step raised more approvals: ask the next one
            update["pending"], update["approval_queue"] = queue[0], queue[1:]
            if step_id is not None:
                closed = (await self._d.steps.history(user, step_id))[-1]
                update["waiting_step"] = await self._wait(closed, queue[0])
        return update

    async def _decide(self, user: UUID, approval: dict[str, str], verdict: str) -> str | None:
        """Record the person's decision. Returns why the step ended, or None when approved.

        A resumed node may run this twice (a crash between the decision and the checkpoint), so an
        approval already decided with this same verdict counts as success."""
        service = self._d.approvals
        if service is None:
            raise MissingSetting("an approval is pending but the loop has no ApprovalService")
        decision = Decision.APPROVE if verdict == "approve" else Decision.REJECT
        approval_id = approval["approval_id"]
        try:
            await service.decide(user, approval_id, approval["fingerprint"], decision)
        except ApprovalMismatch:
            row = await service.get(user, approval_id)
            wanted = ApprovalStatus.APPROVED if verdict == "approve" else ApprovalStatus.REJECTED
            if (
                row is None
                or row.status is not wanted
                or row.fingerprint != approval["fingerprint"]
            ):
                status = row.status if row else None
                if status is ApprovalStatus.CANCELLED:  # an edit to the packet cancelled it
                    return f"approval {approval_id} is no longer pending (packet changed)"
                return f"approval {approval_id} could not be decided: it is {status or 'missing'}"
        if decision is Decision.REJECT:
            return "send rejected by the person; nothing was sent"
        return None
