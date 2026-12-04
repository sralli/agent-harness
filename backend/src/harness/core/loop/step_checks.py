"""The checks a step's code run must pass before the loop accepts it (the output contract)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from harness.domain.context import StepContext
from harness.domain.results import CodeRunResult, Skill


@dataclass(frozen=True)
class CheckFailure:
    check: str  # short name, e.g. "contract.missing_kind"
    detail: str  # one line the model can act on


class StepChecker(Protocol):
    def outputs_brief(self, skill: Skill) -> str:
        """The declared output contract, for the step brief."""
        ...

    async def check(self, ctx: StepContext, skill: Skill, run: CodeRunResult) -> list[CheckFailure]:
        """Every failed check of one finished code run; empty when it passes."""
        ...


class NoChecks:
    """The default checker: declares nothing and fails nothing."""

    def outputs_brief(self, skill: Skill) -> str:  # noqa: ARG002
        return ""

    async def check(
        self,
        ctx: StepContext,  # noqa: ARG002
        skill: Skill,  # noqa: ARG002
        run: CodeRunResult,  # noqa: ARG002
    ) -> list[CheckFailure]:
        return []
