"""Who wrote the code of each skill step, from the stored step and code-run records."""

from __future__ import annotations

from dataclasses import dataclass

from harness.core.loop.run_results import question_of
from harness.domain.records import CodeRunRecord, StepRecord
from harness.domain.types import CodeRunStatus, CodeSource, StepStatus, ToolOutcome

RAN, ASKED, LIMIT = "ran", "asked", "limit"


@dataclass(frozen=True)
class CodeRow:
    agent: str
    phase: str
    skill: str
    source: CodeSource
    attempts: int  # the model's attempts used (0 when a script ran directly)
    last_failure: str | None  # a fallback's last failed check
    outcome: str = RAN  # RAN, ASKED (it stopped to ask the person) or LIMIT (a limit stopped it)


@dataclass(frozen=True)
class CodeTotals:
    skill_steps: int  # steps the model was asked to write
    first_try: int
    after_feedback: int
    fallbacks: int
    asked: int = 0  # steps that stopped to ask the person, whichever attempt that was
    limited: int = 0  # steps a limit stopped


def outcome_of(run: CodeRunRecord | None) -> str:
    """How a step's deciding run ended: it asked the person, a limit stopped it, or it ran on."""
    if run is None:
        return RAN
    if run.status is CodeRunStatus.LIMIT_EXCEEDED:
        return LIMIT
    approval = any(
        c.get("result", {}).get("outcome") == ToolOutcome.APPROVAL_REQUIRED for c in run.calls
    )
    return ASKED if approval or question_of(run.result) else RAN


def code_rows(steps: list[StepRecord], runs: list[CodeRunRecord]) -> list[CodeRow]:
    """One row per step that ran skill code. `steps` holds each step's latest record."""
    rows: list[CodeRow] = []
    for step in steps:
        if step.code_source is None:
            continue
        mine = [r for r in runs if r.step_id == step.step_id]
        # the run that decided the step is the one whose code the step names; the model's
        # attempts before a fallback are the ones just below it
        deciding = max(
            (r for r in mine if r.code_hash == step.code_hash),
            key=lambda r: r.attempt_n,
            default=None,
        )
        used = 0 if deciding is None else deciding.attempt_n
        if step.code_source is CodeSource.FALLBACK:
            used = max(used - 1, 0)
        failure = None
        if step.code_source is CodeSource.FALLBACK:
            last = next((r for r in mine if r.attempt_n == used), None)
            if last is not None:
                failure = one_line(last.failed_checks[-1] if last.failed_checks else last.error)
        rows.append(
            CodeRow(
                step.agent,
                step.phase,
                step.skill or "Unknown",
                step.code_source,
                0 if step.code_source is CodeSource.SCRIPT else used,
                failure,
                outcome_of(deciding),
            )
        )
    return rows


def totals(rows: list[CodeRow]) -> CodeTotals:
    written = [r for r in rows if r.source is not CodeSource.SCRIPT]
    fell = [r for r in written if r.source is CodeSource.FALLBACK]
    asked = [r for r in written if r.outcome == ASKED and r.source is CodeSource.MODEL]
    limited = [r for r in written if r.outcome == LIMIT and r.source is CodeSource.MODEL]
    ran = [r for r in written if r.source is CodeSource.MODEL and r.outcome == RAN]
    first = [r for r in ran if r.attempts == 1]
    return CodeTotals(
        len(written), len(first), len(ran) - len(first), len(fell), len(asked), len(limited)
    )


def totals_line(t: CodeTotals) -> str:
    line = (
        f"{t.first_try} of {t.skill_steps} skill steps ran model-written code on the first "
        f"attempt, {t.after_feedback} after feedback, {t.fallbacks} fell back"
    )
    line += f", {t.asked} stopped to ask a question" if t.asked else ""
    return line + (f", {t.limited} hit a limit" if t.limited else "")


def one_line(text: str | None) -> str | None:
    """A failure as one line: the check's name and the traceback's last line."""
    if text is None or "\n" not in text:
        return text
    name = text.split(":", 1)[0] if ":" in text.splitlines()[0] else ""
    last = next(line.strip() for line in reversed(text.splitlines()) if line.strip())
    return f"{name}: {last}" if name and not last.startswith(name) else last


def render(rows: list[CodeRow]) -> list[str]:
    """The "Who wrote the code" table and its totals, as printable lines."""
    lines = ["Who wrote the code", "agent / phase / skill | source | attempts | last failed check"]
    for r in rows:
        lines.append(
            f"{r.agent} / {r.phase} / {r.skill} | {r.source.value} | {r.attempts} | "
            f"{r.last_failure or '-'}"
        )
    return [*lines, totals_line(totals(rows))]


@dataclass(frozen=True)
class StepCounts:
    code_steps: int
    model_steps: int  # the model's code ran to the end (it is not counted again below)
    asking_steps: int  # the model's code stopped to ask the person something
    limit_steps: int  # a limit stopped the model's code
    fallback_steps: int


def step_counts(rows: list[StepRecord]) -> StepCounts:
    """Count a run's skill steps from its step records. A step's question has a record of its
    own (`<step>-ask`, no skill) and a limit leaves the step partial."""
    latest = {r.step_id: r for r in rows}  # the records are append-only: the last one stands
    asking = {i.removesuffix("-ask") for i in latest if i.endswith("-ask")}
    skill_steps = [r for r in latest.values() if r.code_source is not None and r.skill]
    model = [r for r in skill_steps if r.code_source is CodeSource.MODEL]
    stopped = [r for r in model if r.status is StepStatus.PARTIAL]
    asked = [r for r in model if r.step_id in asking and r not in stopped]
    return StepCounts(
        len(skill_steps),
        len(model) - len(stopped) - len(asked),
        len(asked),
        len(stopped),
        sum(1 for r in skill_steps if r.code_source is CodeSource.FALLBACK),
    )
