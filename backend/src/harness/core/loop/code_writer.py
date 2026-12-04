"""The agentic code step: the model writes a skill's code, the harness runs and checks it.

Up to `MAX_CODE_ATTEMPTS` times: ask the model for code, run it in the sandbox, check the run. A
failed attempt is fed back (the code, the error, every failed check) to the next one. When the last
attempt fails, the skill's tested reference script runs instead and is marked as a fallback.
"""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from harness.core.loop.run_checks import search_failures, swallowed_errors
from harness.core.loop.run_results import asks_person, question_of
from harness.core.loop.state import MAX_CODE_ATTEMPTS
from harness.core.loop.step_brief import write_facts, write_instructions
from harness.core.loop.step_checks import CheckFailure, StepChecker
from harness.core.loop.step_inputs import list_example
from harness.domain.context import StepContext
from harness.domain.decisions import WriteCodeOut
from harness.domain.loop import AgentManifest
from harness.domain.results import CodeRunResult, Limits, ModelInputs, Skill
from harness.domain.types import CodeRunStatus, CodeSource, Purpose
from harness.ports import ModelPort

FALLBACK_REASON = "model code failed the contract {n} times; ran the tested script"
TIME_REASON = "model code used the step's {s:g} s; ran the tested script"
STEP_WALL_SECONDS = 90.0  # wall time all of a step's attempts may use together


@dataclass(frozen=True)
class Attempt:
    """What the executor needs to know about the code it is asked to run."""

    n: int
    source: CodeSource
    plan: str | None = None
    fallback_reason: str | None = None


@dataclass(frozen=True)
class WriteJob:
    ctx: StepContext
    skill: Skill
    tools: tuple[str, ...]
    params: dict[str, Any] | None  # Any: JSON handed to the code as PARAMS
    limits: Limits
    inputs: list[dict[str, Any]]  # Any: JSON artifact summaries
    answered: set[str]  # questions the person already answered
    documents: list[dict[str, Any]]  # Any: JSON samples of the documents the skill names
    available: list[str]  # every document id the person can read


@dataclass(frozen=True)
class Written:
    """How the step's code ended: the deciding run and where its code came from."""

    out: CodeRunResult
    code: str
    source: CodeSource
    fallback_reason: str | None = None


Execute = Callable[[str, Limits, Attempt], Awaitable[CodeRunResult]]
GateNote = Callable[[], Awaitable[str]]
Mark = Callable[[int, list[CheckFailure]], Awaitable[None]]  # attempt n, why it was rejected


CLAIMS_MISSING = re.compile(
    r"\b(no|none|cannot|can't|couldn't|unable|not find|didn't find|found no|where (is|are))\b"
    r".{0,60}\b(notes?|documents?|files?|inputs?|records?|read|access)\b",
    re.IGNORECASE,
)
_ASKS = re.compile(r"\b(ask|asks|question|questions)\b", re.IGNORECASE)


def skill_asks(skill: Skill) -> bool:
    """A skill whose instructions say it asks the person (or that reads the answers) may ask."""
    return "answers" in skill.inputs or _ASKS.search(skill.instructions) is not None


def failures_of(out: CodeRunResult) -> list[CheckFailure]:
    """The run itself must have finished without an error."""
    if out.status is CodeRunStatus.OK:
        return []
    return [CheckFailure(f"run.{out.status.value}", out.error or out.status.value)]


class StepCodeWriter:
    def __init__(
        self,
        model: ModelPort,
        checker: StepChecker,
        manifest: AgentManifest,
        step_seconds: float = STEP_WALL_SECONDS,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._model = model
        self._checker = checker
        self._m = manifest
        self._step_seconds = step_seconds
        self._now = now

    async def run(
        self, job: WriteJob, execute: Execute, gate_note: GateNote, mark: Mark
    ) -> Written:
        """Write, run and check up to MAX_CODE_ATTEMPTS times, then fall back to the script."""
        ctx, skill = job.ctx, job.skill
        instructions = write_instructions(
            self._m,
            ctx.phase,
            skill,
            job.tools,
            self._checker.outputs_brief(skill),
            {"docs.list": list_example(job.available)} if job.available else None,
        )
        history: list[dict[str, Any]] = []  # Any: JSON; append-only
        used = 0
        started = self._now()
        reason = FALLBACK_REASON.format(n=MAX_CODE_ATTEMPTS)
        for n in range(1, MAX_CODE_ATTEMPTS + 1):
            if self._left(started) <= 0:
                reason = TIME_REASON.format(s=self._step_seconds)
                break
            facts = write_facts(
                job.params, job.inputs, history, n, MAX_CODE_ATTEMPTS, job.documents, job.available
            )
            written = await self._model.decide(
                Purpose.WRITE_CODE,
                ModelInputs(facts=facts, instructions=instructions, reference=skill.script),
                WriteCodeOut,
                ctx,
            )
            allowed = self.remaining(job.limits, used).model_copy(
                update={"wall_seconds": min(job.limits.wall_seconds, max(self._left(started), 0.1))}
            )
            before = used
            out = await execute(written.code, allowed, Attempt(n, CodeSource.MODEL, written.plan))
            used += len(out.calls)
            failures = await self.verdict(job, out, n)
            if n == 1 and out.status is CodeRunStatus.OK:  # said once; it is not a failed run later
                failures += swallowed_errors(written.code)
            # a limit that earlier attempts or the step's time caused fails the attempt and the
            # step goes on to the script; the run's own limit on a first attempt ends the step
            stopped = out.status is CodeRunStatus.LIMIT_EXCEEDED and not self._squeezed(
                job.limits, allowed, before
            )
            if not failures or stopped:
                return Written(out, written.code, CodeSource.MODEL)
            history.append(
                {
                    "attempt": n,
                    "plan": written.plan,
                    "code": written.code,
                    "run_status": out.status.value,
                    "error": out.error,
                    "failed_checks": [{"check": f.check, "detail": f.detail} for f in failures],
                    "phase_gate_for_information_only": await gate_note(),
                }
            )
            await mark(n, failures)
        meta = Attempt(MAX_CODE_ATTEMPTS + 1, CodeSource.FALLBACK, None, reason)
        # the tested script has the step's whole allowance: failed attempts cannot starve it
        out = await execute(skill.script, job.limits, meta)
        return Written(out, skill.script, CodeSource.FALLBACK, reason)

    def _left(self, started: float) -> float:
        return self._step_seconds - (self._now() - started)

    @staticmethod
    def _squeezed(limits: Limits, allowed: Limits, used_before: int) -> bool:
        """The attempt had less than the step's allowance: earlier attempts or the step's time
        took the rest."""
        return used_before > 0 or allowed.wall_seconds < limits.wall_seconds

    async def verdict(self, job: WriteJob, out: CodeRunResult, n: int) -> list[CheckFailure]:
        """Why this run is not accepted. A run that asks the person is accepted once the artifacts
        it already saved pass the contract, except that a skill that does not ask is sent back to
        read its inputs before the last attempt."""
        if out.status is not CodeRunStatus.OK:
            return failures_of(out)
        empty = search_failures(out)
        if not asks_person(out, job.answered):
            return [*empty, *await self._checker.check(job.ctx, job.skill, out)]
        if n >= MAX_CODE_ATTEMPTS:
            return []
        return [*empty, *await self.asked_problems(job, out, n)]

    async def asked_problems(self, job: WriteJob, out: CodeRunResult, n: int) -> list[CheckFailure]:
        """Why a run that stopped to ask the person is sent back."""
        question = question_of(out.result)
        if question is None:  # an approval: what the run already saved still has to pass
            return await self._checker.check(job.ctx, job.skill, out, asked=True)
        text = str(question["question"])
        if job.available and CLAIMS_MISSING.search(text):
            listed = ", ".join(job.available)
            return [
                *await self._checker.check(job.ctx, job.skill, out, asked=True),
                CheckFailure(
                    "ask.inputs_exist",
                    f"You asked: {text} These documents exist: {listed}. Read them with "
                    "docs.read(id=...) using these exact ids before asking.",
                ),
            ]
        if not skill_asks(job.skill):
            looked = [f"{a['artifact_id']}@{a['version']}" for a in job.inputs]
            looked += [str(d["id"]) for d in job.documents]
            where = ", ".join(looked) or "its inputs"
            detail = (
                f"You asked: {text} Before asking, read {where}; "
                "ask only if the answer is still missing."
            )
            return [
                *await self._checker.check(job.ctx, job.skill, out, asked=True),
                CheckFailure("ask.too_early", detail),
            ]
        # a skill that may ask: on the first attempt it must have filled what the documents state
        # (the whole contract), later only the artifacts it already saved must pass
        found = await self._checker.check(job.ctx, job.skill, out, asked=n > 1)
        if n == 1 and found:
            hint = CheckFailure(
                "ask.infer_first",
                "Derive each value from the inputs and documents when a line states it or "
                "clearly implies it; ask only for what is truly absent.",
            )
            return [*found, hint]
        return found

    @staticmethod
    def remaining(limits: Limits, used: int) -> Limits:
        """The calls the earlier attempts of this step used are gone from the attempts' budget."""
        return limits.model_copy(update={"max_sdk_calls": max(limits.max_sdk_calls - used, 0)})
