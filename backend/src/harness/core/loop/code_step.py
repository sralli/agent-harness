"""Run a skill or glue code in the sandbox, save the code run, and turn the result into a step."""

from __future__ import annotations

from typing import Any, Protocol

from harness.core.loop.attempt_cleanup import RejectedAttempts
from harness.core.loop.code_writer import Attempt, StepCodeWriter, WriteJob
from harness.core.loop.deps import LoopDeps, emit, ref_of
from harness.core.loop.input_summary import input_artifacts
from harness.core.loop.phase_gate import PhaseGate
from harness.core.loop.run_results import approvals_of, bind_params, question_of, refs_of
from harness.core.loop.state import STEP_SECONDS, LoopState, LoopUpdate
from harness.core.loop.step_checks import CheckFailure
from harness.core.loop.step_inputs import available_documents, document_samples
from harness.domain.context import StepContext
from harness.domain.errors import HarnessError
from harness.domain.loop import AgentManifest
from harness.domain.records import CodeRunRecord, StepRecord
from harness.domain.results import CodeRunResult, Limits, Skill
from harness.domain.types import (
    CodeRunStatus,
    CodeSource,
    CodeWriter,
    EventKind,
    ExecutionMode,
    StepStatus,
)
from harness.ports import SandboxPort

ARTIFACT_CHARS = 4000  # per input artifact shown to the model when it writes code


class ScriptRunner(Protocol):
    """How one skill's work is done: in the sandbox (code mode) or as tool turns (tool mode)."""

    async def run(
        self,
        ctx: StepContext,
        code: str,
        modules: list[str],
        limits: Limits,
        allowed_tools: tuple[str, ...],
        skill: Skill | None = None,
        params: dict[str, Any] | None = None,  # Any: JSON
        request: dict[str, Any] | None = None,  # Any: JSON; tool mode only (see CodeStep)
    ) -> CodeRunResult: ...


class SandboxRunner:
    """Code mode: run the script in the sandbox."""

    def __init__(self, sandbox: SandboxPort) -> None:
        self._sandbox = sandbox

    async def run(
        self,
        ctx: StepContext,
        code: str,
        modules: list[str],
        limits: Limits,
        allowed_tools: tuple[str, ...],
        skill: Skill | None = None,  # noqa: ARG002
        params: dict[str, Any] | None = None,  # noqa: ARG002  # Any: JSON
        request: dict[str, Any] | None = None,  # noqa: ARG002  # Any: JSON; tool mode only
    ) -> CodeRunResult:
        return await self._sandbox.run(ctx, code, modules, limits, allowed_tools)


class CodeStep:
    def __init__(
        self, deps: LoopDeps, manifest: AgentManifest, runner: ScriptRunner | None = None
    ) -> None:
        self._d = deps
        self._m = manifest
        self._runner = runner or SandboxRunner(deps.sandbox)
        self._writer = StepCodeWriter(deps.model, deps.checker, manifest)
        self._gate = PhaseGate(deps, manifest)

    def model_writes(self, skill: Skill | None) -> bool:
        """Code mode with the model as the writer: a skill step's code comes from WRITE_CODE."""
        return (
            skill is not None
            and not skill.script_only
            and self._d.mode is ExecutionMode.CODE
            and self._d.code_writer is CodeWriter.MODEL
        )

    async def run(
        self,
        state: LoopState,
        ctx: StepContext,
        base: StepRecord,
        skill_name: str | None,
        glue: tuple[str, list[str]] | None,
        params: dict[str, Any] | None = None,  # Any: JSON handed to the script as PARAMS
    ) -> tuple[StepRecord, LoopUpdate]:
        """Run one skill (by name) or one piece of glue code. Never raises for a bad run."""
        tools_mode = self._d.mode is ExecutionMode.TOOLS
        base_limits = self._m.limits_for(tools_mode)
        limits = Limits(
            cpu_seconds=base_limits.cpu_seconds,
            memory_mb=base_limits.memory_mb,
            # the 30 s step cap is for sandbox code; tool turns carry their own wall budget
            wall_seconds=base_limits.wall_seconds
            if tools_mode and self._m.tool_limits
            else min(base_limits.wall_seconds, STEP_SECONDS),
            max_sdk_calls=max(base_limits.max_sdk_calls - state.get("tool_calls", 0), 0),
        )
        skill: Skill | None = None
        try:
            if skill_name is not None:
                resolved = self._d.resolver.resolve(self._m.name, skill_name)
                skill = resolved.skill
                if params is None and skill.inputs:  # the loop's inputs, as the skill asked
                    given = {"request": state["message"], "answers": state.get("qa", [])}
                    params = {name: given[name] for name in skill.inputs}
                code, modules = resolved.skill.script, ["harness_sdk"]
                tools, ref = resolved.allowed_tools, resolved.ref
            else:
                assert glue is not None
                code, modules = glue
                tools, ref = tuple(self._m.tools), None
        except HarnessError as err:
            failed = base.model_copy(
                update={"status": StepStatus.FAILED, "blocker": str(err), "next_action": "retry"}
            )
            return failed, {}
        request = (
            {
                "request": state["message"],
                "answers": state.get("qa", []),
                "saved_outputs": state.get("refs", []),
                "input_artifacts": await input_artifacts(
                    self._d.artifacts, ctx.user_id, state.get("refs", [])
                ),
            }
            if tools_mode
            else None
        )
        # model-written code may read its input artifacts: a read-only tool, still the person's own
        model_tools = (
            tuple(dict.fromkeys([*tools, "artifacts.get"]))
            if self.model_writes(skill) and "artifacts.get" in self._m.tools
            else tools
        )
        saved_runs: dict[int, CodeRunRecord] = {}
        attempt_outs: dict[int, CodeRunResult] = {}  # each executed attempt's run, by attempt
        used_calls = 0

        async def execute(source_code: str, allowed: Limits, attempt: Attempt) -> CodeRunResult:
            nonlocal used_calls
            bound = bind_params(source_code, params)
            await emit(self._d, ctx, EventKind.CODE_STARTED, {"skill": ref})
            run_tools = tools if attempt.source is CodeSource.FALLBACK else model_tools
            # the tested script keeps its own lineage; code the model wrote gets the door's
            written = attempt.source is CodeSource.MODEL and source_code != code
            run_ctx = ctx.model_copy(update={"auto_lineage": written})
            out = await self._runner.run(
                run_ctx, bound, modules, allowed, run_tools, skill, params, request
            )
            record = CodeRunRecord(
                code_hash=out.code_hash,
                step_id=ctx.step_id,
                run_id=ctx.run_id,
                user_id=ctx.user_id,
                code=bound,
                status=out.status,
                calls=[c.model_dump(mode="json") for c in out.calls],
                result=out.result,
                error=out.error,
                created_at=self._d.clock.now(),
                source=attempt.source,
                attempt_n=attempt.n,
                plan=attempt.plan,
                fallback_reason=attempt.fallback_reason,
            )
            saved_runs[attempt.n] = record
            await self._d.code_runs.save(record)
            await emit(self._d, ctx, EventKind.CODE_FINISHED, {"status": out.status.value})
            attempt_outs[attempt.n] = out
            used_calls += len(out.calls)
            return out

        source: CodeSource | None = None
        fallback_reason: str | None = None
        if skill is not None and self.model_writes(skill):
            cleanup = RejectedAttempts(self._d.artifacts, self._d.approvals)
            before = await cleanup.existing(ctx)
            turned_down: list[CodeRunResult] = []  # the attempts the contract turned down

            async def gate_note() -> str:
                latest = refs_of(attempt_outs[max(attempt_outs)])
                return await self._gate.note(
                    {**state, "refs": [*state.get("refs", []), *latest]}, ctx
                )

            job = WriteJob(
                ctx=ctx,
                skill=skill,
                tools=model_tools,
                params=params,
                limits=limits,
                inputs=await input_artifacts(
                    self._d.artifacts, ctx.user_id, state.get("refs", []), ARTIFACT_CHARS
                ),
                answered={q["question"] for q in state.get("qa", [])},
                documents=await document_samples(self._d.tools, ctx, skill)
                if self._d.tools is not None
                else [],
                available=await available_documents(self._d.tools, ctx, skill, self._m.tools)
                if self._d.tools is not None
                else [],
            )

            async def mark(n: int, failures: list[CheckFailure]) -> None:
                rejected = saved_runs[n].model_copy(
                    update={"failed_checks": [f"{f.check}: {f.detail}" for f in failures]}
                )
                await self._d.code_runs.save(rejected)
                turned_down.append(attempt_outs[n])
                await cleanup.cancel_approvals(ctx, attempt_outs[n])

            written = await self._writer.run(job, execute, gate_note, mark)
            out, source, fallback_reason = written.out, written.source, written.fallback_reason
            await cleanup.supersede(
                ctx, turned_down, out, before
            )  # only the deciding run's work stays
            if fallback_reason is not None:
                payload = {"skill": ref, "reason": fallback_reason}
                await emit(self._d, ctx, EventKind.CODE_FALLBACK, payload)
        else:
            source = CodeSource.SCRIPT if skill is not None and not tools_mode else None
            out = await execute(code, limits, Attempt(1, source or CodeSource.SCRIPT))
        new_refs = refs_of(out)  # the deciding run's saves; a rejected attempt's are superseded
        update: LoopUpdate = {
            "tool_calls": state.get("tool_calls", 0) + used_calls,
            "refs": [*state.get("refs", []), *new_refs],
        }
        common: dict[str, Any] = {  # Any: model_copy field updates
            "skill": ref,
            "code_hash": out.code_hash,
            "outputs": [ref_of(r) for r in new_refs],
            "code_source": source,
            "fallback_reason": fallback_reason,
        }
        if out.status is CodeRunStatus.OK:
            update["retries"] = 0
            raised = approvals_of(out)
            question = question_of(out.result)
            reads_answers = skill is not None and "answers" in skill.inputs
            if question and question["question"] in {q["question"] for q in state.get("qa", [])}:
                question = None  # asked and answered already: it is not asked again
            if skill_name is not None and not (question and not raised and reads_answers):
                # a skill that asked something new and reads the answers runs again once the
                # person has answered
                update["done_skills"] = [*state.get("done_skills", []), skill_name]
            if raised:  # the run pauses on the first; the rest wait their turn
                update["pending"], update["approval_queue"] = raised[0], raised[1:]
            elif question:
                update["pending"] = question
            done = {**common, "status": StepStatus.DONE, "next_action": "decide"}
            return base.model_copy(update=done), update
        reason = out.error or out.status.value
        if out.status is CodeRunStatus.LIMIT_EXCEEDED:
            partial = {**common, "status": StepStatus.PARTIAL, "blocker": reason}
            return base.model_copy(update=partial), {**update, "stop": f"limit exceeded: {reason}"}
        failed = {**common, "status": StepStatus.FAILED, "blocker": reason, "next_action": "retry"}
        return base.model_copy(update=failed), update
