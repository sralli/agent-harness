"""One version per fixture collection snapshot, including its membership."""

from __future__ import annotations

from harness.core.evidence.versioning import content_hash
from harness.domain.keys import stable_hash
from harness.domain.records import CollectionMember, CollectionVersionRecord
from harness.ports import Clock
from harness.ports.stores import CollectionVersionStore


class CollectionVersioner:
    def __init__(self, store: CollectionVersionStore, clock: Clock) -> None:
        self._store = store
        self._clock = clock

    async def record(
        self, collection: str, members: list[CollectionMember]
    ) -> CollectionVersionRecord:
        """New version when the membership or any member hash changed; else the latest."""
        ordered = sorted(members, key=lambda m: m.member_id)
        digest = content_hash(stable_hash([m.model_dump() for m in ordered]))
        latest = await self._store.latest(collection)
        if latest is not None and latest.members_hash == digest:
            return latest
        row = CollectionVersionRecord(
            collection=collection,
            version=1 if latest is None else latest.version + 1,
            members=ordered,
            members_hash=digest,
            created_at=self._clock.now(),
        )
        await self._store.put(row)
        return row
