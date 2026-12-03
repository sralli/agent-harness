"""Package-local port for sources, excerpts and findings. Every read takes user_id."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from harness.domain.records import ExcerptRecord, FindingRecord, SourceRecord


class EvidenceStore(Protocol):
    async def put_source(self, record: SourceRecord) -> None:
        """Insert. The same source_id twice is a no-op."""
        ...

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
