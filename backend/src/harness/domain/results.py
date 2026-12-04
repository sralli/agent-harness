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


class ContextView(Frozen):
    """What a tool-mode model is shown of its own history after the harness compacted it.

    `history` holds the rows to send, oldest first: a full row (`tool`, `args`, `outcome`, `data`,
    `error`) or a trimmed stub (`trimmed` true, no data). `first_position` is the call position of
    `history[0]`, so a row keeps the same call id when older rows are folded into `summary`.
    """

    history: list[dict[str, Any]]  # Any: JSON rows
    first_position: int = 0
    summary: str | None = None  # one message standing in for every row folded away


class ModelInputs(BaseModel):
    """Facts given to the model for one decision. Plain JSON."""

    facts: dict[str, Any] = Field(default_factory=dict)  # Any: JSON facts, purpose-specific
    instructions: str  # required: say "" on purpose, never by default
    # How tool mode compacted `facts["history"]`. Left out of the dump, so it is not part of the
    # reuse key: a rerun after a crash reuses the recorded answer whatever was trimmed since.
    context: ContextView | None = Field(default=None, exclude=True)
    # Offline only: what the fake model answers for write_code. It is never sent to a live model
    # and is not part of the reuse key.
    reference: str = Field(default="", exclude=True)


class SkillSummary(Frozen):
    name: str
    version: str
    description: str


class RuleSpec(Frozen):
    """One named content rule of an output contract, with the paths and values it reads."""

    name: str
    at: list[str] = Field(default_factory=lambda: [])
    values: list[str] = Field(default_factory=lambda: [])


class GroundSpec(Frozen):
    """Items at `at` must carry a source reference or an explicit marker.

    With `state_key`, each item's state (a dotted key) picks the keys it must carry from
    `states`; `_default` covers an item with no state. `require` lists keys every item carries.
    """

    at: str
    state_key: str | None = None
    states: dict[str, list[str]] = Field(default_factory=lambda: {})
    require: list[str] = Field(default_factory=lambda: [])


class OutputContract(Frozen):
    """What one skill must save for one artifact kind (a trailing `*` in `kind` matches a prefix).

    `shape` is the JSON type of the saved content: an object, a list, or plain text.
    """

    kind: str
    required: bool = True
    shape: Literal["object", "list", "text"] = "object"
    fields: list[str] = Field(default_factory=lambda: [])
    grounded: list[GroundSpec] = Field(default_factory=lambda: [])
    rules: list[RuleSpec] = Field(default_factory=lambda: [])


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
    # The artifacts the skill must save and what they must hold; empty: nothing is checked.
    outputs: list[OutputContract] = Field(default_factory=lambda: [])
    # `code: script` in SKILL.md: the tested script always runs and the model never writes this
    # step's code (D41: the steps that fill and send the counsel forms).
    script_only: bool = False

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
