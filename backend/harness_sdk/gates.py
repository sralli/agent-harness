"""Gate types. Gates live in `agents/<name>/phases.py`, which may import only this SDK.

A gate reads what a phase produced (`GateInput`) and answers with a `GateResult`. The harness
imports these same types, so gates and the loop agree on one definition.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class GateStatus(StrEnum):
    PASSED = "passed"
    PARTIAL = "partial"  # enough to go on, with named gaps
    BLOCKED = "blocked"  # cannot go on; `reason` says what is missing


class GateResult(_Frozen):
    status: GateStatus
    reason: str = ""  # required in practice for PARTIAL and BLOCKED; empty for PASSED


class ArtifactView(_Frozen):
    artifact_id: str
    version: int
    kind: str
    current: bool  # False when the artifact is stale
    content: str = ""  # the saved JSON text, for a gate that must check named fields


class StepView(_Frozen):
    phase: str
    status: str  # a StepStatus value
    outputs: list[str] = Field(default_factory=lambda: [])  # "artifact_id@version"


class GateInput(_Frozen):
    """What a gate may look at: this phase's steps and the artifacts in the run."""

    phase: str
    steps: list[StepView]
    artifacts: list[ArtifactView]
