"""Loop contract types: what the parent loop, agents and sub-agents exchange (architecture 5)."""

from __future__ import annotations

from typing import Annotated, Literal

from harness_sdk.gates import GateInput, GateResult, GateStatus
from pydantic import Field

from harness.domain.results import Limits
from harness.domain.types import Frozen, VersionRef

__all__ = [
    "AgentManifest",
    "AskUser",
    "FinishPhase",
    "GateInput",
    "GateResult",
    "GateStatus",
    "PhaseSpec",
    "RunCode",
    "RunSkill",
    "SpawnChecks",
    "SubagentBrief",
    "TurnAction",
]


class RunSkill(Frozen):
    kind: Literal["run_skill"] = "run_skill"
    skill: str


class RunCode(Frozen):
    kind: Literal["run_code"] = "run_code"
    code: str
    sdk_modules: list[str]


class SubagentBrief(Frozen):
    """A bounded job for one sub-agent. Its result must validate against `result_schema`."""

    subtask_id: str  # hash of the brief; the same brief gives the same id
    objective: str
    inputs: list[VersionRef]
    boundaries: list[str]  # what it must not do
    acceptance: list[str]  # what makes the result good enough
    budget: Limits
    result_schema: str  # name of a registered output schema


class SpawnChecks(Frozen):
    kind: Literal["spawn_checks"] = "spawn_checks"
    briefs: list[SubagentBrief]


class AskUser(Frozen):
    kind: Literal["ask_user"] = "ask_user"
    question: str
    options: list[str]


class FinishPhase(Frozen):
    kind: Literal["finish_phase"] = "finish_phase"
    phase: str


type TurnAction = Annotated[
    RunSkill | RunCode | SpawnChecks | AskUser | FinishPhase, Field(discriminator="kind")
]
"""What the model may choose on one turn of the loop."""


class PhaseSpec(Frozen):
    name: str
    gate: str  # name of the gate function in agents/<name>/phases.py
    skills: tuple[str, ...] = ()  # the skills the model may pick in this phase, in order


class AgentManifest(Frozen):
    name: str
    purpose: str
    instructions: str
    phases: list[PhaseSpec]
    tools: list[str]  # tool names from the catalog
    skills: list[str]  # skill names
    limits: Limits
    tool_limits: Limits | None = None  # tool mode only: one model call per tool call, so higher
    can: list[str] = Field(
        default_factory=lambda: []
    )  # short things the agent does, for the welcome
    examples: list[str] = Field(default_factory=lambda: [])  # example requests, for the welcome

    def limits_for(self, tools_mode: bool) -> Limits:
        """The step budget for the run's mode. Code mode always uses `limits`."""
        return self.tool_limits if tools_mode and self.tool_limits else self.limits
