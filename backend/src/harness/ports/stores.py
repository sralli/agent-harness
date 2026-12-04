"""Storage ports. Every read takes `user_id` and filters by it, except where noted."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from harness.domain.records import (
    ApprovalRecord,
    ArtifactRecord,
    CheckpointRecord,
    CodeRunRecord,
    CollectionVersionRecord,
    ExcerptRecord,
    FindingRecord,
    ModelActivity,
    ModelCallRecord,
    RunRecord,
    SendRecord,
    SourceRecord,
    StepRecord,
    SubtaskRecord,
    ToolCallRecord,
)
from harness.domain.types import ApprovalStatus, RunStatus, SendStatus, VersionRef


class RunStore(Protocol):
    async def put(self, record: RunRecord) -> None:
        """Insert a run. A run that already exists is left as it is."""
        ...

    async def get(self, user_id: UUID, run_id: str) -> RunRecord | None: ...

    async def set_status(
        self, user_id: UUID, run_id: str, status: RunStatus, at: datetime
    ) -> None: ...

    async def list_for_thread(self, user_id: UUID, thread_id: str) -> list[RunRecord]: ...

    async def list_for_user(self, user_id: UUID) -> list[RunRecord]:
        """Every run of one person, oldest first: the thread list reads the newest per thread."""
        ...

    async def list_all(self) -> list[RunRecord]:
        """System-wide, for the change tracker only: every run of every user."""
        ...

    async def list_unfinished(self) -> list[RunRecord]:
        """System-wide, for boot recovery only: runs in RUNNING (they crashed) or CRASHED."""
        ...


class StepStore(Protocol):
    """Append-only step history. Every read filters by user_id."""

    async def append(self, record: StepRecord) -> StepRecord:
        """Add one event. Never overwrites. Returns the record with `seq` set."""
        ...

    async def list_for_run(self, user_id: UUID, run_id: str) -> list[StepRecord]:
        """The latest event of each step, in the order the steps first appeared."""
        ...

    async def history(self, user_id: UUID, step_id: str) -> list[StepRecord]:
        """Every event of one step, oldest first."""
        ...


class CodeRunStore(Protocol):
    async def save(self, record: CodeRunRecord) -> None:
        """Insert, or replace the run with the same (step_id, code_hash)."""
        ...

    async def get(self, user_id: UUID, step_id: str, code_hash: str) -> CodeRunRecord | None: ...


class ToolCallLog(Protocol):
    async def put(self, record: ToolCallRecord) -> None:
        """Insert. The same call_key twice keeps the first record."""
        ...

    async def get(self, user_id: UUID, call_key: str) -> ToolCallRecord | None: ...

    async def list_for_run(self, user_id: UUID, run_id: str) -> list[ToolCallRecord]: ...


class ModelCallStore(Protocol):
    async def put(self, record: ModelCallRecord) -> None:
        """Insert. The same call_key twice keeps the first record."""
        ...

    async def get(self, user_id: UUID, call_key: str) -> ModelCallRecord | None: ...

    async def activity(self, user_id: UUID, run_id: str, step_id: str) -> ModelActivity:
        """Calls recorded for this step (any attempt, any purpose) and the time of the latest."""
        ...


class ArtifactStore(Protocol):
    """Versioned outputs with their inputs."""

    async def save(self, record: ArtifactRecord) -> None:
        """Insert a version. Saving the same (artifact_id, version) twice is a no-op."""
        ...

    async def get(
        self, user_id: UUID, artifact_id: str, version: int | None = None
    ) -> ArtifactRecord | None:
        """A version, or the latest when `version` is None."""
        ...

    async def list_for_user(self, user_id: UUID) -> list[ArtifactRecord]: ...

    async def dependents(self, user_id: UUID, ref: VersionRef) -> list[ArtifactRecord]:
        """Artifacts whose `inputs` contain `ref`."""
        ...

    async def mark_stale(self, user_id: UUID, ref: VersionRef, reason: str) -> None:
        """Set status STALE with `reason`. Raises NotFound for an unknown version."""
        ...


class CollectionVersionStore(Protocol):
    """Fixture collection snapshots. Shared by all users, so no user_id."""

    async def put(self, record: CollectionVersionRecord) -> None:
        """Insert. The same (collection, version) twice is a no-op."""
        ...

    async def latest(self, collection: str) -> CollectionVersionRecord | None: ...


class SubtaskStore(Protocol):
    async def save(self, record: SubtaskRecord) -> None:
        """Insert, or replace the subtask with the same id (saved by id)."""
        ...

    async def get(self, user_id: UUID, subtask_id: str) -> SubtaskRecord | None: ...

    async def list_for_run(self, user_id: UUID, run_id: str) -> list[SubtaskRecord]: ...


class ApprovalStore(Protocol):
    async def put(self, record: ApprovalRecord) -> None: ...

    async def get(self, user_id: UUID, approval_id: str) -> ApprovalRecord | None: ...

    async def decide(
        self,
        user_id: UUID,
        approval_id: str,
        fingerprint: str,
        status: ApprovalStatus,
        decided_by: str,
        decided_at: datetime,
        edited_args: dict[str, object] | None,
    ) -> ApprovalRecord:
        """Approve or reject a pending approval. Raises ApprovalMismatch when it is not pending
        or `fingerprint` is not the one stored; NotFound when it does not exist."""
        ...

    async def list_pending(self, user_id: UUID, thread_id: str | None) -> list[ApprovalRecord]:
        """Pending approvals, for one thread, or for the user when `thread_id` is None."""
        ...

    async def list_for_packet(
        self, user_id: UUID, packet_id: str, packet_version: int
    ) -> list[ApprovalRecord]:
        """Every approval asked for this packet version, whatever its status."""
        ...

    async def cancel_for_packet(
        self, user_id: UUID, packet_id: str, packet_version: int
    ) -> list[str]:
        """Cancel pending approvals on this packet version. Returns the cancelled ids."""
        ...


class SendLedger(Protocol):
    """Send records: intent, sent, unknown."""

    async def record_intent(self, record: SendRecord) -> bool:
        """Write intent. Returns False if this send_key already exists (no duplicate)."""
        ...

    async def mark(
        self,
        user_id: UUID,
        send_key: str,
        status: SendStatus,
        delivery_id: str | None,
        at: datetime,
    ) -> None: ...

    async def get(self, user_id: UUID, send_key: str) -> SendRecord | None: ...

    async def list_by_status(self, status: SendStatus) -> list[SendRecord]:
        """System-wide, for boot recovery only (settling sends left in INTENT)."""
        ...


class CheckpointStore(Protocol):
    """Where a run resumes after a restart. THIN PATH ONLY, removed in WP12.

    WP12 replaces this with LangGraph's saver and drops `run_checkpoints`. Do not build on it.
    """

    async def save(self, record: CheckpointRecord) -> None: ...

    async def load(self, user_id: UUID, run_id: str) -> CheckpointRecord | None: ...


class SourceStore(Protocol):
    """Where the gateway saves a fetched page as a source."""

    async def put_source(self, record: SourceRecord) -> None:
        """Insert. The same source_id twice is a no-op."""
        ...


class EvidenceStore(SourceStore, Protocol):
    """Sources, excerpts and findings. Every read takes `user_id`."""

    async def get_source(self, user_id: UUID, source_id: str) -> SourceRecord | None: ...

    async def list_sources(self, user_id: UUID) -> list[SourceRecord]: ...

    async def put_excerpt(self, record: ExcerptRecord) -> None: ...

    async def get_excerpt(self, user_id: UUID, excerpt_id: str) -> ExcerptRecord | None: ...

    async def list_excerpts(self, user_id: UUID, source_id: str) -> list[ExcerptRecord]: ...

    async def put_finding(self, record: FindingRecord) -> None: ...

    async def get_finding(self, user_id: UUID, finding_id: str) -> FindingRecord | None: ...

    async def list_findings(self, user_id: UUID) -> list[FindingRecord]: ...

    async def replace_finding(self, record: FindingRecord) -> None:
        """Overwrite a finding. Used only to add a conflict link from the other side."""
        ...
