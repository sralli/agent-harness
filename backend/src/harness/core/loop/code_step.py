"""Run a skill or glue code in the sandbox, save the code run, and turn the result into a step."""

from __future__ import annotations

import json
from typing import Any, Protocol

from pydantic import BaseModel

from harness.core.loop.deps import LoopDeps, emit, ref_of
from harness.core.loop.input_summary import input_artifacts
from harness.core.loop.state import STEP_SECONDS, LoopState, LoopUpdate
from harness.domain.context import StepContext
from harness.domain.errors import HarnessError
from harness.domain.loop import AgentManifest
from harness.domain.records import CodeRunRecord, StepRecord
from harness.domain.results import CodeRunResult, Limits, Skill
from harness.domain.types import CodeRunStatus, EventKind, ExecutionMode, StepStatus, ToolOutcome
from harness.ports import SandboxPort


def _refs(result: CodeRunResult) -> list[str]:
    out: list[str] = []
    for call in result.calls:
        data = call.result.data
        if "artifact_id" in data and "version" in data:
            out.append(f"{data['artifact_id']}@{int(data['version'])}")
    return out


def _approvals(result: CodeRunResult) -> list[dict[str, Any]]:  # Any: JSON
    """Approvals the tool door raised during this run, once each, oldest first."""
    seen: dict[str, dict[str, Any]] = {}  # Any: JSON
    for call in result.calls:
        data = call.result.data
        if call.result.outcome is ToolOutcome.APPROVAL_REQUIRED and "approval_id" in data:
            seen.setdefault(str(data["approval_id"]), data)
    return [
        {
            "question": f"Approve sending {d['packet']} to {d['recipient']}?",
            "options": ["approve", "reject"],
            "approval": {k: str(d[k]) for k in ("approval_id", "fingerprint", "packet")},
        }
        for d in seen.values()
    ]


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
            max_sdk_calls=base_limits.max_sdk_calls - state.get("tool_calls", 0),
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
        if params is not None:  # data, not code: one JSON string literal, escaped by repr
            code = f"import json as _json\nPARAMS = _json.loads({json.dumps(params)!r})\n{code}"
        await emit(self._d, ctx, EventKind.CODE_STARTED, {"skill": ref})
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
        out = await self._runner.run(ctx, code, modules, limits, tools, skill, params, request)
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
        await emit(self._d, ctx, EventKind.CODE_FINISHED, {"status": out.status.value})
        new_refs = _refs(out)  # kept even when the run stopped early
        update: LoopUpdate = {
            "tool_calls": state.get("tool_calls", 0) + len(out.calls),
            "refs": [*state.get("refs", []), *new_refs],
        }
        common: dict[str, Any] = {  # Any: model_copy field updates
            "skill": ref,
            "code_hash": out.code_hash,
            "outputs": [ref_of(r) for r in new_refs],
        }
        if out.status is CodeRunStatus.OK:
            update["retries"] = 0
            raised = _approvals(out)
            question = _question(out.result)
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
