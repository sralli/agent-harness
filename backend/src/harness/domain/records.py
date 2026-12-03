"""Record models: one per table in architecture section 4 (migration 0000)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from harness.domain.types import Maybe, StepStatus

JsonObj = dict[str, Any]  # Any: JSON column payloads


class Record(BaseModel):
    """Base for every stored row. Rows owned by a person carry user_id."""


class UserRecord(Record):
    user_id: str
    email: str
    created_at: datetime | None = None


class SessionRecord(Record):
    thread_id: str
    user_id: str
    agent: str


class StepRecord(Record):
    step_id: str
    run_id: str
    user_id: str
    agent: str
    phase: str
    skill: str | None = None  # "name@version" when a skill ran
    status: StepStatus
    blocker: str | None = None
    input_versions: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    next_action: str | None = None
    attempt: int = 1


class CodeRunRecord(Record):
    code_hash: str
    step_id: str
    user_id: str
    code: str
    calls: list[JsonObj] = Field(default_factory=lambda: [])
    result: str | None = None
    error: str | None = None


class ToolCallRecord(Record):
    call_key: str
    step_id: str
    user_id: str
    tool: str
    args_hash: str
    outcome: JsonObj
    attempt: int = 1
    error: str | None = None


class ModelCallRecord(Record):
    call_key: str
    step_id: str
    user_id: str
    purpose: str
    mode: str
    model: str
    output: JsonObj


class ArtifactRecord(Record):
    artifact_id: str
    version: int
    kind: str
    user_id: str
    content: str
    content_hash: str
    status: Literal["current", "stale"] = "current"
    inputs: list[str] = Field(default_factory=list)  # "artifact_id@version"


class CollectionVersionRecord(Record):
    collection: str
    version: int
    members_hash: str


class SourceRecord(Record):
    source_id: str
    user_id: str
    url: str
    content_hash: str
    fetched: Maybe[str]


class ExcerptRecord(Record):
    excerpt_id: str
    user_id: str
    source_id: str
    quote: str


class FindingRecord(Record):
    finding_id: str
    user_id: str
    kind: Literal["fact", "vendor_claim", "inference", "unknown"]
    statement: str
    excerpt_ids: list[str] = Field(default_factory=list)


class ApprovalRecord(Record):
    approval_id: str
    user_id: str
    action: JsonObj
    fingerprint: str
    packet_ref: str
    status: Literal["pending", "approved", "rejected", "cancelled"] = "pending"


class SendRecord(Record):
    send_key: str
    user_id: str
    approval_id: str
    status: Literal["intent", "sent", "unknown"]
    delivery_id: str | None = None


class SelectionRecord(Record):
    selection_id: str
    user_id: str
    version: int
    candidates: list[str]


class FormFieldRecord(Record):
    form_id: str
    user_id: str
    name: str
    value: Maybe[str]
    status: Literal["complete", "missing", "needs_counsel"]


class CounselPacketRecord(Record):
    packet_id: str
    version: int
    user_id: str
    candidate: str
    readiness: JsonObj = Field(default_factory=dict)


class CheckpointRecord(Record):
    """Spine checkpoint of a run: where to resume. LangGraph's own tables come later."""

    run_id: str
    user_id: str
    next_index: int
    state: JsonObj = Field(default_factory=dict)
