"""Record models: one per table in architecture section 4 (migration 0000).

Every row that belongs to a person carries `user_id`. Timestamps come from the injected Clock.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from harness.domain.loop import SubagentBrief
from harness.domain.types import (
    ApprovalStatus,
    ArtifactStatus,
    CodeRunStatus,
    CodeSource,
    EntityRef,
    ExecutionMode,
    FetchStatus,
    FieldStatus,
    FindingKind,
    Frozen,
    Maybe,
    Readiness,
    RunStatus,
    SendStatus,
    StepStatus,
    ToolOutcome,
    VersionRef,
)

JsonObj = dict[str, Any]  # Any: JSON column payloads


class Record(BaseModel):
    """Base for every stored row."""


class SessionRecord(Record):
    thread_id: str
    user_id: UUID
    agent: str


class RunRecord(Record):
    """One run of an agent in a thread. Recovery reads `status` on boot."""

    run_id: str
    thread_id: str
    user_id: UUID
    agent: str
    status: RunStatus
    created_at: datetime
    mode: ExecutionMode = ExecutionMode.CODE
    updated_at: datetime


class StepRecord(Record):
    """One event in a step's life. The table is append-only: a step's current state is its
    latest row, and every earlier row stays as history."""

    step_id: str
    run_id: str
    thread_id: str
    user_id: UUID
    agent: str
    phase: str
    skill: str | None = None  # "name@version" when a skill ran
    status: StepStatus
    blocker: str | None = None
    input_versions: list[VersionRef] = Field(default_factory=lambda: [])
    outputs: list[VersionRef] = Field(default_factory=lambda: [])
    next_action: str | None = None
    attempt: int = 1
    started_at: datetime
    finished_at: datetime | None = None  # None until the step ends
    code_hash: str | None = None  # the code run that did the work, if any
    parent_step_id: str | None = None
    subtask_id: str | None = None
    seq: int | None = None  # order of writing; the store assigns it on append
    mode: ExecutionMode = ExecutionMode.CODE  # how the step did its work
    code_source: CodeSource | None = None  # who wrote the code the step ran; None: no skill code
    fallback_reason: str | None = None  # why the tested script ran instead of the model's code


class CodeRunRecord(Record):
    code_hash: str
    step_id: str
    run_id: str
    user_id: UUID
    code: str
    status: CodeRunStatus
    calls: list[JsonObj] = Field(default_factory=lambda: [])
    result: str | None = None
    error: str | None = None
    created_at: datetime
    source: CodeSource = CodeSource.SCRIPT
    attempt_n: int = 1  # which of the step's code attempts this was
    plan: str | None = None  # the model's one-line plan for this code
    fallback_reason: str | None = None  # set on the code run of a fallback
    failed_checks: list[str] = Field(default_factory=lambda: [])  # "check: detail", if rejected

    @property
    def fallback(self) -> bool:
        return self.source is CodeSource.FALLBACK


class ToolCallRecord(Record):
    call_key: str
    run_id: str
    step_id: str
    user_id: UUID
    tool: str
    args_hash: str
    args_summary: str = ""  # one line for the chat; never holds secrets (domain.labels)
    outcome: ToolOutcome
    result: JsonObj = Field(default_factory=dict)
    attempt: int = 1
    position: int | None = None  # call position in the code run; None outside code
    code_hash: str | None = None
    error: str | None = None
    created_at: datetime


class ModelCallRecord(Record):
    call_key: str  # (run, step, attempt, purpose, inputs_hash); see domain.keys
    run_id: str
    step_id: str
    attempt: int
    user_id: UUID
    purpose: str
    inputs_hash: str
    mode: str
    model: str
    output: JsonObj
    created_at: datetime


class ModelActivity(Frozen):
    """How often one step asked the model, and when it last did. Read from the model call log."""

    calls: int
    last_at: datetime | None  # None when the step has not asked yet


class ArtifactRecord(Record):
    artifact_id: str
    version: int
    kind: str
    user_id: UUID
    content: str
    content_hash: str
    status: ArtifactStatus = ArtifactStatus.CURRENT
    stale_reason: str | None = None  # set exactly when status is STALE
    inputs: list[VersionRef | EntityRef] = Field(default_factory=lambda: [])
    created_at: datetime

    @model_validator(mode="after")
    def _stale_has_reason(self) -> ArtifactRecord:
        if (self.status is ArtifactStatus.STALE) != (self.stale_reason is not None):
            raise ValueError("stale_reason is required when stale, and only then")
        return self


class CollectionMember(BaseModel):
    member_id: str
    member_hash: str


class CollectionVersionRecord(Record):
    """One hashed snapshot of a fixture collection. Not per-user: fixtures are shared."""

    collection: str
    version: int
    members: list[CollectionMember]
    members_hash: str
    created_at: datetime


class SourceRecord(Record):
    source_id: str
    user_id: UUID
    url: str
    content_hash: str
    fetch_status: FetchStatus
    fetched_at: Maybe[datetime]  # Unverified when the fetch failed


class ExcerptRecord(Record):
    excerpt_id: str
    user_id: UUID
    source_id: str
    quote: str
    locator: str  # where in the source: page, paragraph, claim number
    units: Maybe[str]  # unit of any figure in the quote, when it has one


class FindingRecord(Record):
    finding_id: str
    user_id: UUID
    kind: FindingKind
    statement: str
    excerpt_ids: list[str] = Field(default_factory=lambda: [])
    conflicts_with: list[str] = Field(default_factory=lambda: [])  # finding ids


class ApprovalRecord(Record):
    approval_id: str
    user_id: UUID
    run_id: str
    thread_id: str
    step_id: str
    agent: str
    tool: str
    recipient: str
    packet_id: str
    packet_version: int
    input_versions: list[VersionRef] = Field(default_factory=lambda: [])
    action: JsonObj  # the exact action the person sees and approves
    fingerprint: str  # hash of `action`; a decision must quote it
    status: ApprovalStatus = ApprovalStatus.PENDING
    requested_at: datetime
    decided_by: str | None = None  # None while pending
    decided_at: datetime | None = None
    edited_args: JsonObj | None = None  # set when the person edited the action before approving


class SendRecord(Record):
    send_key: str
    user_id: UUID
    approval_id: str
    packet_ref: VersionRef
    status: SendStatus
    delivery_id: str | None = None  # None until the firm confirms
    created_at: datetime
    updated_at: datetime


class SelectionRecord(Record):
    selection_id: str
    user_id: UUID
    version: int
    candidates: list[str]


class FormFieldRecord(Record):
    form_id: str
    packet_version: int  # part of the key, so version 1 survives when version 2 is built
    user_id: UUID
    name: str
    value: Maybe[str]
    status: FieldStatus


class CounselPacketRecord(Record):
    packet_id: str
    version: int
    user_id: UUID
    candidate: str
    readiness: Readiness = Readiness.DRAFT
    inputs: list[VersionRef] = Field(default_factory=lambda: [])


class SubtaskRecord(Record):
    """A sub-agent job. `subtask_id` is the hash of the brief, so the same job is saved once."""

    subtask_id: str
    user_id: UUID
    run_id: str
    parent_step_id: str
    brief: SubagentBrief
    status: StepStatus
    result: JsonObj | None = None  # None until the sub-agent finishes
    created_at: datetime
    updated_at: datetime


class CheckpointRecord(Record):
    """Thin path only, removed in WP12 (LangGraph's saver replaces it). Do not build on it."""

    run_id: str
    user_id: UUID
    next_index: int
    state: JsonObj = Field(default_factory=dict)
