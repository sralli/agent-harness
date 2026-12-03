"""Compare two versions of a collection, including members that were added or removed."""

from __future__ import annotations

from harness.core.changes.models import CollectionDelta, MemberChange
from harness.domain.records import CollectionVersionRecord
from harness.domain.types import VersionRef


def diff_versions(old: CollectionVersionRecord, new: CollectionVersionRecord) -> CollectionDelta:
    before = {m.member_id: m.member_hash for m in old.members}
    after = {m.member_id: m.member_hash for m in new.members}
    changes = [
        MemberChange(member_id=i, kind="added") for i in sorted(after.keys() - before.keys())
    ]
    changes += [
        MemberChange(member_id=i, kind="changed")
        for i in sorted(after.keys() & before.keys())
        if after[i] != before[i]
    ]
    changes += [
        MemberChange(member_id=i, kind="removed") for i in sorted(before.keys() - after.keys())
    ]
    return CollectionDelta(
        collection=new.collection,
        old=VersionRef(id=old.collection, version=old.version),
        new=VersionRef(id=new.collection, version=new.version),
        changes=changes,
    )
