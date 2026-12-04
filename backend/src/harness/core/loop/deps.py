"""What every loop part is given, and small helpers they share."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from harness.core.approvals import ApprovalService
from harness.core.loop.context_policy import ContextSettings
from harness.core.loop.gates import GateProvider
from harness.core.loop.step_checks import NoChecks, StepChecker
from harness.core.skills import SkillResolver
from harness.domain.context import StepContext
from harness.domain.loop import SubagentBrief
from harness.domain.results import HarnessEvent
from harness.domain.types import CodeWriter, EventKind, ExecutionMode, VersionRef
from harness.ports import (
    ArtifactStore,
    Clock,
    CodeRunStore,
    EventSink,
    ModelCallStore,
    ModelPort,
    SandboxPort,
    StepStore,
    ToolPort,
)


class SubagentRunner(Protocol):
    """Runs read-only sub-agents for `spawn_checks` (WP15)."""

    async def run(self, ctx: StepContext, briefs: list[SubagentBrief]) -> list[VersionRef]: ...


@dataclass(frozen=True)
class LoopDeps:
    model: ModelPort
    sandbox: SandboxPort
    resolver: SkillResolver
    steps: StepStore
    code_runs: CodeRunStore
    artifacts: ArtifactStore
    events: EventSink
    clock: Clock
    gates: GateProvider
    subagents: SubagentRunner | None = None
    approvals: ApprovalService | None = None  # decides the approvals a paused run waits on
    mode: ExecutionMode = ExecutionMode.CODE  # how steps do their work
    code_writer: CodeWriter = CodeWriter.MODEL  # code mode: who writes a skill step's code
    checker: StepChecker = field(default_factory=NoChecks)  # the output contract of a step
    tools: ToolPort | None = None  # the tool door; tool mode calls it directly
    context: ContextSettings = ContextSettings()  # tool mode: when to trim, idle-compact, summarise
    model_calls: ModelCallStore | None = None  # lets tool mode see how long a step sat idle
    # Optional override of a phase's skills ({agent: {phase: skills}}); by default a phase runs
    # the skills its agent's manifest lists for it.
    phase_skills: Mapping[str, Mapping[str, tuple[str, ...]]] = field(
        default_factory=dict[str, Mapping[str, tuple[str, ...]]]
    )


def ref_of(text: str) -> VersionRef:
    """Parse `artifact_id@version`."""
    ident, _, version = text.rpartition("@")
    return VersionRef(id=ident, version=int(version))


async def emit(
    deps: LoopDeps, ctx: StepContext, kind: EventKind, payload: dict[str, Any]
) -> None:  # Any: JSON
    await deps.events.emit(
        HarnessEvent(
            kind=kind,
            user_id=ctx.user_id,
            run_id=ctx.run_id,
            thread_id=ctx.thread_id,
            at=deps.clock.now(),
            payload=payload,
        )
    )
