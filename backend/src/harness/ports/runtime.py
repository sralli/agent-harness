from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from harness.domain.context import StepContext
from harness.domain.results import CodeRunResult, Limits, Skill, SkillSummary, ToolResult


class ToolPort(Protocol):
    """The tool door. Every tool call passes through it."""

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        """Check permission, reuse a logged result for the same call key, run, log, return.

        Denied or failed calls come back as ToolResult(ok=False); they do not raise.
        """
        ...


class SandboxPort(Protocol):
    async def run(
        self, ctx: StepContext, code: str, sdk_modules: list[str], limits: Limits
    ) -> CodeRunResult:
        """Run `code` with only `sdk_modules` importable; SDK calls go to the ToolPort.

        Raises SandboxViolation for forbidden imports and LimitExceeded for budget overruns.
        """
        ...


class SkillsPort(Protocol):
    def index(self, agent: str) -> list[SkillSummary]:
        """Summaries of the skills this agent may use."""
        ...

    def load(self, name: str) -> Skill:
        """Load a skill by name. Raises NotFound."""
        ...


class Clock(Protocol):
    """Injected so replay is deterministic."""

    def now(self) -> datetime: ...


class IdFactory(Protocol):
    def new_id(self, prefix: str) -> str:
        """A fresh id such as `art_1f3a...`."""
        ...
