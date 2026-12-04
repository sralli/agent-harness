"""In-memory fakes behind the ports, plus the system Clock and IdFactory."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from uuid import UUID

from harness.domain.errors import ApprovalMismatch, NotFound
from harness.domain.loop import AgentManifest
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
from harness.domain.results import DeliveryReceipt, DeliveryRequest, HarnessEvent
from harness.domain.types import (
    ApprovalStatus,
    ArtifactStatus,
    RunStatus,
    SendStatus,
    VersionRef,
)


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class UuidIds:
    def new_id(self, prefix: str) -> str:
        return f"{prefix}_{uuid.uuid4().hex[:12]}"


class MemoryRunStore:
    def __init__(self) -> None:
        self._rows: dict[str, RunRecord] = {}

    async def put(self, record: RunRecord) -> None:
        self._rows.setdefault(record.run_id, record)

    async def get(self, user_id: UUID, run_id: str) -> RunRecord | None:
        row = self._rows.get(run_id)
        return row if row and row.user_id == user_id else None

    async def set_status(self, user_id: UUID, run_id: str, status: RunStatus, at: datetime) -> None:
        row = await self.get(user_id, run_id)
        if row is None:
            raise NotFound(f"run {run_id}")
        self._rows[run_id] = row.model_copy(update={"status": status, "updated_at": at})

    async def list_for_thread(self, user_id: UUID, thread_id: str) -> list[RunRecord]:
        return [r for r in self._rows.values() if r.user_id == user_id and r.thread_id == thread_id]

    async def list_for_user(self, user_id: UUID) -> list[RunRecord]:
        return [r for r in self._rows.values() if r.user_id == user_id]

    async def list_all(self) -> list[RunRecord]:
        return list(self._rows.values())

    async def list_unfinished(self) -> list[RunRecord]:
        return [
            r for r in self._rows.values() if r.status in (RunStatus.RUNNING, RunStatus.CRASHED)
        ]


class MemoryStepStore:
    def __init__(self) -> None:
        self._events: list[StepRecord] = []

    async def append(self, record: StepRecord) -> StepRecord:
        stored = record.model_copy(update={"seq": len(self._events) + 1})
        self._events.append(stored)
        return stored

    async def list_for_run(self, user_id: UUID, run_id: str) -> list[StepRecord]:
        latest: dict[str, StepRecord] = {}  # dicts keep first-insert order
        for e in self._events:
            if e.user_id == user_id and e.run_id == run_id:
                latest[e.step_id] = e
        return list(latest.values())

    async def history(self, user_id: UUID, step_id: str) -> list[StepRecord]:
        return [e for e in self._events if e.user_id == user_id and e.step_id == step_id]


class MemoryCodeRunStore:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, str, int], CodeRunRecord] = {}

    async def save(self, record: CodeRunRecord) -> None:
        self._rows[(record.step_id, record.code_hash, record.attempt_n)] = record

    async def list_for_user(self, user_id: UUID) -> list[CodeRunRecord]:
        return [r for r in self._rows.values() if r.user_id == user_id]

    async def get(self, user_id: UUID, step_id: str, code_hash: str) -> CodeRunRecord | None:
        rows = [
            r
            for (sid, h, _), r in self._rows.items()
            if sid == step_id and h == code_hash and r.user_id == user_id
        ]
        return max(rows, key=lambda r: r.attempt_n, default=None)


class MemoryToolCallLog:
    def __init__(self) -> None:
        self._rows: dict[str, ToolCallRecord] = {}

    async def put(self, record: ToolCallRecord) -> None:
        self._rows.setdefault(record.call_key, record)

    async def get(self, user_id: UUID, call_key: str) -> ToolCallRecord | None:
        row = self._rows.get(call_key)
        return row if row and row.user_id == user_id else None

    async def list_for_run(self, user_id: UUID, run_id: str) -> list[ToolCallRecord]:
        return [r for r in self._rows.values() if r.user_id == user_id and r.run_id == run_id]


class MemoryEvidenceStore:
    def __init__(self) -> None:
        self._sources: dict[tuple[UUID, str], SourceRecord] = {}
        self._excerpts: dict[str, ExcerptRecord] = {}
        self._findings: dict[str, FindingRecord] = {}

    async def put_source(self, record: SourceRecord) -> None:
        self._sources.setdefault((record.user_id, record.source_id), record)

    async def get_source(self, user_id: UUID, source_id: str) -> SourceRecord | None:
        return self._sources.get((user_id, source_id))

    async def list_sources(self, user_id: UUID) -> list[SourceRecord]:
        return [r for r in self._sources.values() if r.user_id == user_id]

    async def put_excerpt(self, record: ExcerptRecord) -> None:
        self._excerpts.setdefault(record.excerpt_id, record)

    async def get_excerpt(self, user_id: UUID, excerpt_id: str) -> ExcerptRecord | None:
        row = self._excerpts.get(excerpt_id)
        return row if row and row.user_id == user_id else None

    async def list_excerpts(self, user_id: UUID, source_id: str) -> list[ExcerptRecord]:
        return [
            r for r in self._excerpts.values() if r.user_id == user_id and r.source_id == source_id
        ]

    async def put_finding(self, record: FindingRecord) -> None:
        self._findings.setdefault(record.finding_id, record)

    async def get_finding(self, user_id: UUID, finding_id: str) -> FindingRecord | None:
        row = self._findings.get(finding_id)
        return row if row and row.user_id == user_id else None

    async def list_findings(self, user_id: UUID) -> list[FindingRecord]:
        return [r for r in self._findings.values() if r.user_id == user_id]

    async def replace_finding(self, record: FindingRecord) -> None:
        current = self._findings.get(record.finding_id)
        if current is None or current.user_id == record.user_id:
            self._findings[record.finding_id] = record


class MemoryModelCallStore:
    def __init__(self) -> None:
        self._rows: dict[str, ModelCallRecord] = {}

    async def put(self, record: ModelCallRecord) -> None:
        self._rows.setdefault(record.call_key, record)

    async def get(self, user_id: UUID, call_key: str) -> ModelCallRecord | None:
        row = self._rows.get(call_key)
        return row if row and row.user_id == user_id else None

    async def activity(self, user_id: UUID, run_id: str, step_id: str) -> ModelActivity:
        times = [
            r.created_at
            for r in self._rows.values()
            if r.user_id == user_id and r.run_id == run_id and r.step_id == step_id
        ]
        return ModelActivity(calls=len(times), last_at=max(times) if times else None)


class MemoryArtifactStore:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, int], ArtifactRecord] = {}

    async def save(self, record: ArtifactRecord) -> None:
        self._rows.setdefault((record.artifact_id, record.version), record)

    async def get(
        self, user_id: UUID, artifact_id: str, version: int | None = None
    ) -> ArtifactRecord | None:
        rows = [
            r for (aid, _), r in self._rows.items() if aid == artifact_id and r.user_id == user_id
        ]
        if version is not None:
            rows = [r for r in rows if r.version == version]
        return max(rows, key=lambda r: r.version, default=None)

    async def list_for_user(self, user_id: UUID) -> list[ArtifactRecord]:
        return [r for r in self._rows.values() if r.user_id == user_id]

    async def dependents(self, user_id: UUID, ref: VersionRef) -> list[ArtifactRecord]:
        return [r for r in await self.list_for_user(user_id) if ref in r.inputs]

    async def mark_stale(self, user_id: UUID, ref: VersionRef, reason: str) -> None:
        row = await self.get(user_id, ref.id, ref.version)
        if row is None:
            raise NotFound(f"artifact {ref}")
        self._rows[(ref.id, ref.version)] = row.model_copy(
            update={"status": ArtifactStatus.STALE, "stale_reason": reason}
        )


class MemoryCollectionVersionStore:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, int], CollectionVersionRecord] = {}

    async def put(self, record: CollectionVersionRecord) -> None:
        self._rows.setdefault((record.collection, record.version), record)

    async def latest(self, collection: str) -> CollectionVersionRecord | None:
        rows = [r for (c, _), r in self._rows.items() if c == collection]
        return max(rows, key=lambda r: r.version, default=None)


class MemorySubtaskStore:
    def __init__(self) -> None:
        self._rows: dict[str, SubtaskRecord] = {}

    async def save(self, record: SubtaskRecord) -> None:
        self._rows[record.subtask_id] = record

    async def get(self, user_id: UUID, subtask_id: str) -> SubtaskRecord | None:
        row = self._rows.get(subtask_id)
        return row if row and row.user_id == user_id else None

    async def list_for_run(self, user_id: UUID, run_id: str) -> list[SubtaskRecord]:
        return [r for r in self._rows.values() if r.user_id == user_id and r.run_id == run_id]


class MemoryApprovalStore:
    def __init__(self) -> None:
        self._rows: dict[str, ApprovalRecord] = {}

    async def put(self, record: ApprovalRecord) -> None:
        self._rows[record.approval_id] = record

    async def get(self, user_id: UUID, approval_id: str) -> ApprovalRecord | None:
        row = self._rows.get(approval_id)
        return row if row and row.user_id == user_id else None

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
        row = await self.get(user_id, approval_id)
        if row is None:
            raise NotFound(f"approval {approval_id}")
        if row.status is not ApprovalStatus.PENDING or row.fingerprint != fingerprint:
            raise ApprovalMismatch(f"approval {approval_id} is not pending with that fingerprint")
        done = row.model_copy(
            update={
                "status": status,
                "decided_by": decided_by,
                "decided_at": decided_at,
                "edited_args": edited_args,
            }
        )
        self._rows[approval_id] = done
        return done

    async def list_pending(self, user_id: UUID, thread_id: str | None) -> list[ApprovalRecord]:
        return [
            r
            for r in self._rows.values()
            if r.user_id == user_id
            and r.status is ApprovalStatus.PENDING
            and (thread_id is None or r.thread_id == thread_id)
        ]

    async def list_for_packet(
        self, user_id: UUID, packet_id: str, packet_version: int
    ) -> list[ApprovalRecord]:
        return [
            r
            for r in self._rows.values()
            if r.user_id == user_id
            and r.packet_id == packet_id
            and r.packet_version == packet_version
        ]

    async def cancel_for_packet(
        self, user_id: UUID, packet_id: str, packet_version: int
    ) -> list[str]:
        hit = [
            r
            for r in await self.list_pending(user_id, None)
            if r.packet_id == packet_id and r.packet_version == packet_version
        ]
        for r in hit:
            self._rows[r.approval_id] = r.model_copy(update={"status": ApprovalStatus.CANCELLED})
        return [r.approval_id for r in hit]


class MemorySendLedger:
    def __init__(self) -> None:
        self._rows: dict[str, SendRecord] = {}

    async def record_intent(self, record: SendRecord) -> bool:
        if record.send_key in self._rows:
            return False
        self._rows[record.send_key] = record
        return True

    async def mark(
        self,
        user_id: UUID,
        send_key: str,
        status: SendStatus,
        delivery_id: str | None,
        at: datetime,
    ) -> None:
        row = await self.get(user_id, send_key)
        if row is None:
            raise NotFound(f"send {send_key}")
        self._rows[send_key] = row.model_copy(
            update={"status": status, "delivery_id": delivery_id, "updated_at": at}
        )

    async def get(self, user_id: UUID, send_key: str) -> SendRecord | None:
        row = self._rows.get(send_key)
        return row if row and row.user_id == user_id else None

    async def list_by_status(self, status: SendStatus) -> list[SendRecord]:
        return [r for r in self._rows.values() if r.status is status]


class MemoryCheckpointStore:
    """Thin path only, removed in WP12."""

    def __init__(self) -> None:
        self._rows: dict[str, CheckpointRecord] = {}

    async def save(self, record: CheckpointRecord) -> None:
        self._rows[record.run_id] = record

    async def load(self, user_id: UUID, run_id: str) -> CheckpointRecord | None:
        row = self._rows.get(run_id)
        return row if row and row.user_id == user_id else None


class MemoryEventSink:
    def __init__(self) -> None:
        self.events: list[HarnessEvent] = []

    async def emit(self, event: HarnessEvent) -> None:
        self.events.append(event)


class MemoryDelivery:
    """A stand-in for the mock firm: remembers receipts by key."""

    def __init__(self, clock: SystemClock | None = None) -> None:
        self._receipts: dict[str, DeliveryReceipt] = {}
        self._clock = clock or SystemClock()

    async def send(self, request: DeliveryRequest) -> DeliveryReceipt:
        if request.key not in self._receipts:
            self._receipts[request.key] = DeliveryReceipt(
                key=request.key,
                delivery_id=f"del_{len(self._receipts) + 1}",
                received_at=self._clock.now(),
            )
        return self._receipts[request.key]

    async def query(self, key: str) -> DeliveryReceipt | None:
        return self._receipts.get(key)


class MemoryAgents:
    def __init__(self, manifests: list[AgentManifest]) -> None:
        self._by_name = {m.name: m for m in manifests}

    def names(self) -> list[str]:
        return sorted(self._by_name)

    def get(self, name: str) -> AgentManifest:
        try:
            return self._by_name[name]
        except KeyError:
            raise NotFound(f"agent {name}") from None

    def reload(self) -> None:
        return None
