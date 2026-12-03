"""In-memory EvidenceStore for tests and offline runs."""

from __future__ import annotations

from uuid import UUID

from harness.domain.records import ExcerptRecord, FindingRecord, SourceRecord


class MemoryEvidenceStore:
    def __init__(self) -> None:
        self._sources: dict[str, SourceRecord] = {}
        self._excerpts: dict[str, ExcerptRecord] = {}
        self._findings: dict[str, FindingRecord] = {}

    async def put_source(self, record: SourceRecord) -> None:
        self._sources.setdefault(record.source_id, record)

    async def get_source(self, user_id: UUID, source_id: str) -> SourceRecord | None:
        row = self._sources.get(source_id)
        return row if row and row.user_id == user_id else None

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
        self._findings[record.finding_id] = record
