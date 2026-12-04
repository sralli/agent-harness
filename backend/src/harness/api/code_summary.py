"""Who wrote the code of each skill step, from the stored step and code-run records."""

from __future__ import annotations

from dataclasses import dataclass

from harness.domain.records import CodeRunRecord, StepRecord
from harness.domain.types import CodeSource


@dataclass(frozen=True)
class CodeRow:
    agent: str
    phase: str
    skill: str
    source: CodeSource
    attempts: int  # the model's attempts used (0 when a script ran directly)
    last_failure: str | None  # a fallback's last failed check


@dataclass(frozen=True)
class CodeTotals:
    skill_steps: int  # steps the model was asked to write
    first_try: int
    after_feedback: int
    fallbacks: int


def code_rows(steps: list[StepRecord], runs: list[CodeRunRecord]) -> list[CodeRow]:
    """One row per step that ran skill code. `steps` holds each step's latest record."""
    rows: list[CodeRow] = []
    for step in steps:
        if step.code_source is None:
            continue
        model = [r for r in runs if r.step_id == step.step_id and r.source is CodeSource.MODEL]
        last = max(model, key=lambda r: r.attempt_n, default=None)
        failure = None
        if step.code_source is CodeSource.FALLBACK and last is not None:
            failure = last.failed_checks[-1] if last.failed_checks else last.error
        rows.append(
            CodeRow(
                step.agent,
                step.phase,
                step.skill or "Unknown",
                step.code_source,
                last.attempt_n if last else 0,
                failure,
            )
        )
    return rows


def totals(rows: list[CodeRow]) -> CodeTotals:
    written = [r for r in rows if r.source is not CodeSource.SCRIPT]
    fell = [r for r in written if r.source is CodeSource.FALLBACK]
    first = [r for r in written if r.source is CodeSource.MODEL and r.attempts == 1]
    return CodeTotals(len(written), len(first), len(written) - len(first) - len(fell), len(fell))


def totals_line(t: CodeTotals) -> str:
    return (
        f"{t.first_try} of {t.skill_steps} skill steps ran model-written code on the first "
        f"attempt, {t.after_feedback} after feedback, {t.fallbacks} fell back"
    )


def render(rows: list[CodeRow]) -> list[str]:
    """The "Who wrote the code" table and its totals, as printable lines."""
    lines = ["Who wrote the code", "agent / phase / skill | source | attempts | last failed check"]
    for r in rows:
        lines.append(
            f"{r.agent} / {r.phase} / {r.skill} | {r.source.value} | {r.attempts} | "
            f"{r.last_failure or '-'}"
        )
    return [*lines, totals_line(totals(rows))]
