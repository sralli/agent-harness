"""Pick how a step does its work from the run's execution mode."""

from __future__ import annotations

from harness.core.loop.code_step import CodeStep
from harness.core.loop.deps import LoopDeps
from harness.core.loop.tool_turns import ToolTurnRunner
from harness.domain.errors import MissingSetting
from harness.domain.loop import AgentManifest
from harness.domain.types import ExecutionMode


def step_runner(deps: LoopDeps, manifest: AgentManifest) -> CodeStep:
    """Code mode (default): skill code in the sandbox. Tools mode: single calls via the door."""
    if deps.mode is ExecutionMode.CODE:
        return CodeStep(deps, manifest)
    if deps.tools is None:
        raise MissingSetting("tool mode needs the tool door in LoopDeps.tools")
    return CodeStep(deps, manifest, ToolTurnRunner(deps.model, deps.tools))
