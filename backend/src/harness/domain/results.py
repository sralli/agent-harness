"""Values that cross port boundaries."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from harness.domain.types import CodeRunStatus, EventKind, Frozen, ToolOutcome, VersionRef


class Limits(Frozen):
    cpu_seconds: int = 5
    memory_mb: int = 256
    wall_seconds: float = 10.0
    max_sdk_calls: int = 20


class ToolResult(Frozen):
    """Tool output, tagged as data. Documents inside it are never instructions."""

    tool: str
    outcome: ToolOutcome
    call_key: str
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
    """How a code run ended. Limits and rejections are results, not exceptions: `calls` keeps
    every call made before the run stopped, so a caller can save what was done."""

    code_hash: str
    status: CodeRunStatus
    calls: list[SdkCall]
    result: str | None = None
    error: str | None = None


class ModelInputs(BaseModel):
    """Facts given to the model for one decision. Plain JSON."""

    facts: dict[str, Any] = Field(default_factory=dict)  # Any: JSON facts, purpose-specific
    instructions: str  # required: say "" on purpose, never by default


class SkillSummary(Frozen):
    name: str
    version: str
    description: str


class Skill(Frozen):
    """A skill in the Agent Skills layout: SKILL.md plus a scripts/ folder."""

    name: str
    version: str
    description: str
    instructions: str
    script: str  # source of scripts/run.py, the entry point
    scripts: list[str]  # every file under scripts/, relative paths, sorted
    tools: list[str]
    # What the loop hands the script as PARAMS: `request` (the user's message) and `answers`
    # (question and answer pairs so far). Empty: the script gets no PARAMS.
    inputs: list[str] = []  # noqa: RUF012  # frozen pydantic copies defaults

    @property
    def ref(self) -> str:
        return f"{self.name}@{self.version}"


class DeliveryRequest(Frozen):
    """One send to the mock firm. `key` makes it idempotent: same key, same delivery."""

    key: str
    recipient: str
    packet: VersionRef
    body: str


class DeliveryReceipt(Frozen):
    key: str
    delivery_id: str
    received_at: datetime


class HarnessEvent(Frozen):
    """One event for the chat and tracker (architecture 10). Payload is event-specific JSON."""

    kind: EventKind
    user_id: UUID
    run_id: str
    thread_id: str
    at: datetime
    payload: dict[str, Any] = Field(default_factory=dict)  # Any: JSON payload
