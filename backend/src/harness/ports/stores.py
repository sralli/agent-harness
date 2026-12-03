from __future__ import annotations

from typing import Protocol

from harness.domain.records import (
    ApprovalRecord,
    ArtifactRecord,
    CheckpointRecord,
    SendRecord,
    StepRecord,
)


class StepStore(Protocol):
    """StepRecord read/write. Every read filters by user_id."""

    async def upsert(self, record: StepRecord) -> None:
        """Insert or replace by step_id."""
        ...

    async def list_for_run(self, user_id: str, run_id: str) -> list[StepRecord]:
        """Steps of one run, in write order."""
        ...


class ArtifactStore(Protocol):
    """Versioned outputs with their inputs."""

    async def save(self, record: ArtifactRecord) -> None:
        """Insert a version. Saving the same (artifact_id, version) twice is a no-op."""
        ...

    async def get(
        self, user_id: str, artifact_id: str, version: int | None = None
    ) -> ArtifactRecord | None:
        """A version, or the latest when `version` is None."""
        ...

    async def list_for_user(self, user_id: str) -> list[ArtifactRecord]: ...


class ApprovalStore(Protocol):
    async def put(self, record: ApprovalRecord) -> None: ...

    async def get(self, user_id: str, approval_id: str) -> ApprovalRecord | None: ...


class SendLedger(Protocol):
    """Send records: intent, sent, unknown."""

    async def record_intent(self, record: SendRecord) -> bool:
        """Write intent. Returns False if this send_key already exists (no duplicate)."""
        ...

    async def mark(
        self, user_id: str, send_key: str, status: str, delivery_id: str | None
    ) -> None: ...

    async def get(self, user_id: str, send_key: str) -> SendRecord | None: ...


class CheckpointStore(Protocol):
    """Where a run resumes after a restart."""

    async def save(self, record: CheckpointRecord) -> None: ...

    async def load(self, user_id: str, run_id: str) -> CheckpointRecord | None: ...
