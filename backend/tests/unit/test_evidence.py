"""WP10 acceptance tests: artifact versions, excerpts, aggregates, user scoping."""

import pytest
from tests.support import ALICE, BOB, T0
from tests.support_evidence import MemoryEvidenceStore

from harness.adapters.memory import MemoryArtifactStore, MemoryCollectionVersionStore
from harness.core.evidence import (
    ArtifactVersioner,
    CollectionVersioner,
    EvidenceService,
    sum_known,
)
from harness.core.evidence.service import ExcerptMismatch
from harness.domain.errors import NotFound
from harness.domain.records import CollectionMember
from harness.domain.types import FindingKind, Known, Unknown, Unverified, VersionRef

pytestmark = pytest.mark.asyncio


class FixedClock:
    def now(self):  # type: ignore[no-untyped-def]
        return T0


class CountingIds:
    def __init__(self) -> None:
        self.n = 0

    def new_id(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}_{self.n}"


def _service() -> EvidenceService:
    return EvidenceService(MemoryEvidenceStore(), FixedClock(), CountingIds())


async def test_changed_content_makes_next_version_unchanged_returns_same() -> None:
    store = MemoryArtifactStore()
    v = ArtifactVersioner(store, FixedClock())
    one = await v.save(ALICE, "a1", "report", "alpha")
    again = await v.save(ALICE, "a1", "report", "alpha")
    two = await v.save(ALICE, "a1", "report", "beta")
    assert (one.version, again.version, two.version) == (1, 1, 2)
    assert (await store.get(ALICE, "a1", 1)) is not None  # old version kept
    assert len(await store.list_for_user(ALICE)) == 2
    assert two.content_hash != one.content_hash


async def test_inputs_are_stored_and_a_changed_input_makes_a_version() -> None:
    v = ArtifactVersioner(MemoryArtifactStore(), FixedClock())
    one = await v.save(ALICE, "a1", "report", "x", [VersionRef(id="c", version=1)])
    two = await v.save(ALICE, "a1", "report", "x", [VersionRef(id="c", version=2)])
    assert one.inputs == [VersionRef(id="c", version=1)]
    assert two.version == 2


async def test_artifact_reads_are_scoped_to_the_user() -> None:
    store = MemoryArtifactStore()
    await ArtifactVersioner(store, FixedClock()).save(ALICE, "a1", "report", "x")
    assert await store.get(BOB, "a1") is None
    # Same id, other user: Bob's first save is not Alice's version 2.
    bob = await ArtifactVersioner(store, FixedClock()).save(BOB, "a1", "report", "y")
    assert bob.version == 1


async def test_collection_version_changes_with_membership() -> None:
    cv = CollectionVersioner(MemoryCollectionVersionStore(), FixedClock())
    a = CollectionMember(member_id="m1", member_hash="h1")
    b = CollectionMember(member_id="m2", member_hash="h2")
    v1 = await cv.record("patents", [a, b])
    same = await cv.record("patents", [b, a])
    v2 = await cv.record("patents", [a])
    v3 = await cv.record("patents", [a, CollectionMember(member_id="m2", member_hash="changed")])
    assert (v1.version, same.version, v2.version, v3.version) == (1, 1, 2, 3)
    assert [m.member_id for m in v3.members] == ["m1", "m2"]


async def test_excerpt_text_matches_source_byte_for_byte() -> None:
    svc = _service()
    text = "Sensor range 8 m (±0.5 m)\nPrice: £120"
    src = await svc.add_source(ALICE, "https://example.test/a", text)
    exc = await svc.add_excerpt(ALICE, src.source_id, text, "range 8 m (±0.5 m)", "line 1", "m")
    assert exc.quote.encode() in text.encode()
    assert exc.units == Known(value="m")
    assert await svc.verify_excerpt(ALICE, exc.excerpt_id, text)
    assert not await svc.verify_excerpt(ALICE, exc.excerpt_id, text.replace("8 m", "9 m"))
    with pytest.raises(ExcerptMismatch):
        await svc.add_excerpt(ALICE, src.source_id, text, "range 8 m (+-0.5 m)", "line 1")
    with pytest.raises(ExcerptMismatch):
        await svc.add_excerpt(ALICE, src.source_id, text + " ", "Price", "line 2")


async def test_excerpt_without_unit_has_unknown_units() -> None:
    svc = _service()
    src = await svc.add_source(ALICE, "u", "hello world")
    exc = await svc.add_excerpt(ALICE, src.source_id, "hello world", "hello", "p1")
    assert isinstance(exc.units, Unknown)


async def test_failed_fetch_is_unverified_not_dated() -> None:
    from harness.domain.types import FetchStatus

    svc = _service()
    src = await svc.add_source(ALICE, "u", None, FetchStatus.FAILED)
    assert isinstance(src.fetched_at, Unverified)


async def test_findings_need_excerpts_and_conflicts_show_both_ways() -> None:
    svc = _service()
    text = "Range 8 m. Range 12 m."
    src = await svc.add_source(ALICE, "u", text)
    e1 = await svc.add_excerpt(ALICE, src.source_id, text, "Range 8 m", "s1", "m")
    e2 = await svc.add_excerpt(ALICE, src.source_id, text, "Range 12 m", "s2", "m")
    f1 = await svc.add_finding(ALICE, FindingKind.FACT, "range is 8 m", [e1.excerpt_id])
    f2 = await svc.add_finding(
        ALICE, FindingKind.VENDOR_CLAIM, "range is 12 m", [e2.excerpt_id], [f1.finding_id]
    )
    store_f1 = await svc._store.get_finding(ALICE, f1.finding_id)  # pyright: ignore[reportPrivateUsage]
    assert store_f1 is not None and store_f1.conflicts_with == [f2.finding_id]
    with pytest.raises(ExcerptMismatch):
        await svc.add_finding(ALICE, FindingKind.FACT, "no evidence", [])
    unknown = await svc.add_finding(ALICE, FindingKind.UNKNOWN, "warranty length", [])
    assert unknown.excerpt_ids == []


async def test_evidence_reads_are_scoped_to_the_user() -> None:
    svc = _service()
    src = await svc.add_source(ALICE, "u", "text")
    exc = await svc.add_excerpt(ALICE, src.source_id, "text", "text", "p1")
    assert await svc._store.get_source(BOB, src.source_id) is None  # pyright: ignore[reportPrivateUsage]
    assert await svc._store.list_sources(BOB) == []  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(NotFound):
        await svc.add_excerpt(BOB, src.source_id, "text", "text", "p1")
    with pytest.raises(NotFound):
        await svc.add_finding(BOB, FindingKind.FACT, "x", [exc.excerpt_id])


async def test_unknown_never_sums_to_zero() -> None:
    assert sum_known([]).value == Unknown(reason="no known values")
    allmiss = sum_known([Unknown(), Unverified()])
    assert isinstance(allmiss.value, Unknown) and allmiss.missing == 2
    mixed = sum_known([Known(value=2.0), Unknown(), Known(value=3.5)])
    assert isinstance(mixed.value, Unknown) and (mixed.known, mixed.missing) == (2, 1)
    assert mixed.known_subtotal == Known(value=5.5)
    full = sum_known([Known(value=2.0), Known(value=3.5)])
    assert full.value == Known(value=5.5)
    zero = sum_known([Known(value=0.0)])
    assert zero.value == Known(value=0.0)  # a real zero stays distinguishable


async def test_unknown_conflict_id_raises_and_stores_nothing() -> None:
    store = MemoryEvidenceStore()
    svc = EvidenceService(store, FixedClock(), CountingIds())
    src = await svc.add_source(ALICE, "https://x", "text")
    exc = await svc.add_excerpt(ALICE, src.source_id, "text", "text", "p1")
    ok = await svc.add_finding(ALICE, FindingKind.FACT, "a", [exc.excerpt_id])
    with pytest.raises(NotFound):
        await svc.add_finding(
            ALICE, FindingKind.FACT, "b", [exc.excerpt_id], [ok.finding_id, "fnd_missing"]
        )
    stored = await store.list_findings(ALICE)
    assert [f.finding_id for f in stored] == [ok.finding_id]
    assert stored[0].conflicts_with == []
