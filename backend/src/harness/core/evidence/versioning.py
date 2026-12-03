"""Save an artifact as a new version only when its content or inputs changed."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from uuid import UUID

from harness.domain.records import ArtifactRecord
from harness.domain.types import EntityRef, VersionRef
from harness.ports import Clock
from harness.ports.stores import ArtifactStore


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


class ArtifactVersioner:
    """Old versions are kept. Unchanged content and inputs return the existing latest version."""

    def __init__(self, store: ArtifactStore, clock: Clock) -> None:
        self._store = store
        self._clock = clock

    async def save(
        self,
        user_id: UUID,
        artifact_id: str,
        kind: str,
        content: str,
        inputs: Sequence[VersionRef | EntityRef] | None = None,
    ) -> ArtifactRecord:
        refs = list(inputs or [])
        digest = content_hash(content)
        latest = await self._store.get(user_id, artifact_id)
        if latest is not None and latest.content_hash == digest and latest.inputs == refs:
            return latest
        record = ArtifactRecord(
            artifact_id=artifact_id,
            version=1 if latest is None else latest.version + 1,
            kind=kind,
            user_id=user_id,
            content=content,
            content_hash=digest,
            inputs=refs,
            created_at=self._clock.now(),
        )
        await self._store.save(record)
        return record
