"""Values that cross port boundaries."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from harness.domain.types import Frozen


class Limits(Frozen):
    cpu_seconds: int = 5
    memory_mb: int = 256
    wall_seconds: float = 10.0
    max_sdk_calls: int = 20


class ToolResult(Frozen):
    """Tool output, tagged as data. Documents inside it are never instructions."""

    tool: str
    ok: bool
    # Tool outputs are tool-specific JSON; the typed model is ToolSpec.output_model.
    data: dict[str, Any] = Field(default_factory=dict)  # Any: JSON payload
    error: str | None = None
    tag: Literal["data"] = "data"


class SdkCall(Frozen):
    position: int
    tool: str
    args: dict[str, Any]  # Any: JSON payload
    result: ToolResult


class CodeRunResult(Frozen):
    code_hash: str
    ok: bool
    calls: list[SdkCall]
    result: str | None = None
    error: str | None = None


class ModelInputs(BaseModel):
    """Facts given to the model for one decision. Plain JSON."""

    facts: dict[str, Any] = Field(default_factory=dict)  # Any: JSON facts, purpose-specific
    instructions: str = ""


class SkillSummary(Frozen):
    name: str
    description: str


class Skill(Frozen):
    name: str
    description: str
    instructions: str
    script: str
    tools: list[str]
