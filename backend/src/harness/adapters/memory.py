"""In-memory fakes behind the ports, plus the system Clock and IdFactory."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from harness.domain.records import ArtifactRecord, CheckpointRecord, StepRecord


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class UuidIds:
    def new_id(self, prefix: str) -> str:
        return f"{prefix}_{uuid.uuid4().hex[:12]}"


class MemoryStepStore:
    def __init__(self) -> None:
        self._rows: dict[str, StepRecord] = {}

    async def upsert(self, record: StepRecord) -> None:
        self._rows[record.step_id] = record

    async def list_for_run(self, user_id: str, run_id: str) -> list[StepRecord]:
        return [r for r in self._rows.values() if r.user_id == user_id and r.run_id == run_id]


class MemoryArtifactStore:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, int], ArtifactRecord] = {}

    async def save(self, record: ArtifactRecord) -> None:
        self._rows.setdefault((record.artifact_id, record.version), record)

    async def get(
        self, user_id: str, artifact_id: str, version: int | None = None
    ) -> ArtifactRecord | None:
        rows = [
            r for (aid, _), r in self._rows.items() if aid == artifact_id and r.user_id == user_id
        ]
        if version is not None:
            rows = [r for r in rows if r.version == version]
        return max(rows, key=lambda r: r.version, default=None)

    async def list_for_user(self, user_id: str) -> list[ArtifactRecord]:
        return [r for r in self._rows.values() if r.user_id == user_id]


class MemoryCheckpointStore:
    def __init__(self) -> None:
        self._rows: dict[str, CheckpointRecord] = {}

    async def save(self, record: CheckpointRecord) -> None:
        self._rows[record.run_id] = record

    async def load(self, user_id: str, run_id: str) -> CheckpointRecord | None:
        row = self._rows.get(run_id)
        return row if row and row.user_id == user_id else None
