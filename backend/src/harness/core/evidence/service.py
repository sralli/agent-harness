"""Sources, excerpts and findings, with the checks that keep evidence honest."""

from __future__ import annotations

import hashlib
from uuid import UUID

from harness.core.evidence.store import EvidenceStore
from harness.domain.errors import HarnessError, NotFound
from harness.domain.records import ExcerptRecord, FindingRecord, SourceRecord
from harness.domain.types import FetchStatus, FindingKind, Known, Unknown, Unverified
from harness.ports import Clock, IdFactory


class ExcerptMismatch(HarnessError):
    """The quote is not in the source text, or the text is not the saved source."""


class EvidenceService:
    def __init__(self, store: EvidenceStore, clock: Clock, ids: IdFactory) -> None:
        self._store = store
        self._clock = clock
        self._ids = ids

    async def add_source(
        self, user_id: UUID, url: str, text: str | None, status: FetchStatus = FetchStatus.OK
    ) -> SourceRecord:
        """Save a fetched page. A failed fetch keeps its row, with Unverified date and no text."""
        ok = status is FetchStatus.OK and text is not None
        record = SourceRecord(
            source_id=self._ids.new_id("src"),
            user_id=user_id,
            url=url,
            content_hash=hashlib.sha256((text or "").encode("utf-8")).hexdigest(),
            fetch_status=status,
            fetched_at=(
                Known(value=self._clock.now()) if ok else Unverified(reason=f"fetch {status.value}")
            ),
        )
        await self._store.put_source(record)
        return record

    async def add_excerpt(
        self,
        user_id: UUID,
        source_id: str,
        source_text: str,
        quote: str,
        locator: str,
        units: str | None = None,
    ) -> ExcerptRecord:
        source = await self._store.get_source(user_id, source_id)
        if source is None:
            raise NotFound(f"source {source_id}")
        if hashlib.sha256(source_text.encode("utf-8")).hexdigest() != source.content_hash:
            raise ExcerptMismatch(f"text does not match saved source {source_id}")
        if not quote or quote.encode("utf-8") not in source_text.encode("utf-8"):
            raise ExcerptMismatch(f"quote is not in source {source_id}")
        record = ExcerptRecord(
            excerpt_id=self._ids.new_id("exc"),
            user_id=user_id,
            source_id=source_id,
            quote=quote,
            locator=locator,
            units=Known(value=units) if units else Unknown(reason="no unit in the quote"),
        )
        await self._store.put_excerpt(record)
        return record

    async def verify_excerpt(self, user_id: UUID, excerpt_id: str, source_text: str) -> bool:
        """True when the stored quote is byte for byte inside the source text."""
        excerpt = await self._store.get_excerpt(user_id, excerpt_id)
        if excerpt is None:
            raise NotFound(f"excerpt {excerpt_id}")
        return excerpt.quote.encode("utf-8") in source_text.encode("utf-8")

    async def add_finding(
        self,
        user_id: UUID,
        kind: FindingKind,
        statement: str,
        excerpt_ids: list[str],
        conflicts_with: list[str] | None = None,
    ) -> FindingRecord:
        """Facts and vendor claims need an excerpt; an unknown or inference may have none.

        A conflict is recorded on both findings, so it shows from either side.
        """
        for eid in excerpt_ids:
            if await self._store.get_excerpt(user_id, eid) is None:
                raise NotFound(f"excerpt {eid}")
        if kind in (FindingKind.FACT, FindingKind.VENDOR_CLAIM) and not excerpt_ids:
            raise ExcerptMismatch(f"a {kind.value} needs at least one excerpt")
        others = conflicts_with or []
        targets: list[FindingRecord] = []
        for oid in others:
            other = await self._store.get_finding(user_id, oid)
            if other is None:
                raise NotFound(f"finding {oid}")
            targets.append(other)
        record = FindingRecord(
            finding_id=self._ids.new_id("fnd"),
            user_id=user_id,
            kind=kind,
            statement=statement,
            excerpt_ids=excerpt_ids,
            conflicts_with=others,
        )
        await self._store.put_finding(record)
        for other in targets:
            if record.finding_id not in other.conflicts_with:
                updated = other.model_copy(
                    update={"conflicts_with": [*other.conflicts_with, record.finding_id]}
                )
                await self._store.replace_finding(updated)
        return record
