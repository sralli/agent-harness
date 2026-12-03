from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from harness.domain.context import StepContext
from harness.domain.loop import AgentManifest
from harness.domain.results import (
    CodeRunResult,
    DeliveryReceipt,
    DeliveryRequest,
    HarnessEvent,
    Limits,
    Skill,
    SkillSummary,
    ToolResult,
)


class ToolPort(Protocol):
    """The tool door. Every tool call passes through it."""

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        """Check permission (agent list, ctx.allowed_tools, ctx.read_only), reuse a logged result
        for the same call key (`domain.keys.tool_call_key`), run, log, return.

        Every outcome comes back as a ToolResult with a ToolOutcome; calls do not raise.
        """
        ...


class ToolBackend(Protocol):
    """Runs the tools behind the door (fixtures today). The door does permission, budget and
    logging; the backend only runs a tool."""

    def names(self) -> list[str]:
        """Every tool this backend can run."""
        ...

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        """Run one tool. Never raises: every outcome comes back as a ToolResult."""
        ...


class SandboxPort(Protocol):
    async def run(
        self,
        ctx: StepContext,
        code: str,
        sdk_modules: list[str],
        limits: Limits,
        allowed_tools: tuple[str, ...],
        skill_scripts_dir: Path | None = None,
    ) -> CodeRunResult:
        """Run `code` with only `sdk_modules` importable; SDK calls go to the ToolPort with
        `allowed_tools` as this run's tool view. `skill_scripts_dir` (None: no skill) is added to
        the import path so a skill's helper scripts can be imported.

        Never raises for bad code or budget overruns: status is REJECTED for forbidden imports
        or calls, LIMIT_EXCEEDED for budget overruns (with the calls made so far), FAILED when
        the code raised.
        """
        ...

    async def close_run(self, run_id: str) -> None:
        """Stop and remove anything still running for this run."""
        ...

    async def cleanup_orphans(self) -> int:
        """Boot recovery: remove leftovers from a previous process. Returns how many."""
        ...


class SkillsPort(Protocol):
    def index(self, agent: str) -> list[SkillSummary]:
        """Summaries of the skills this agent may use."""
        ...

    def load(self, name: str) -> Skill:
        """Load a skill by name. Raises NotFound, or ManifestInvalid for a malformed SKILL.md."""
        ...


class AgentRegistry(Protocol):
    def names(self) -> list[str]: ...

    def get(self, name: str) -> AgentManifest:
        """Raises NotFound for an unknown agent."""
        ...

    def reload(self) -> None:
        """Re-read every manifest. Raises ManifestInvalid; the old set stays loaded."""
        ...


class EventSink(Protocol):
    """Where events for the chat and tracker go. Emitting never blocks a run."""

    async def emit(self, event: HarnessEvent) -> None: ...


class DeliveryPort(Protocol):
    """The mock firm's receiving side. Idempotent by key."""

    async def send(self, request: DeliveryRequest) -> DeliveryReceipt:
        """Same key twice returns the first receipt; no second delivery."""
        ...

    async def query(self, key: str) -> DeliveryReceipt | None:
        """None when the firm never received this key (recovery then marks the send unknown)."""
        ...


class Clock(Protocol):
    """Injected so replay is deterministic."""

    def now(self) -> datetime: ...


class IdFactory(Protocol):
    def new_id(self, prefix: str) -> str:
        """A fresh id such as `art_1f3a...`."""
        ...
