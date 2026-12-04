"""Safe-write tools: excerpts and versioned artifacts."""

from __future__ import annotations

import hashlib

from harness.adapters.tools.base import ToolHandler
from harness.adapters.tools.world import FixtureWorld
from harness.domain.context import StepContext
from harness.domain.errors import NotFound, ToolFailure
from harness.domain.keys import stable_hash
from harness.domain.records import ArtifactRecord
from harness.domain.tools import (
    ArtifactOut,
    ArtifactRefOut,
    ExcerptIn,
    ExcerptOut,
    GetArtifactIn,
    SaveArtifactIn,
)
from harness.domain.types import ArtifactStatus, EntityRef, VersionRef
from harness.ports import ArtifactStore, Clock


def artifact_id_for(ctx: StepContext, *parts: str) -> str:
    """Stable id per person and name, so saving again makes the next version."""
    return "art_" + stable_hash([str(ctx.user_id), *parts])[:16]


async def save_version(
    store: ArtifactStore,
    clock: Clock,
    ctx: StepContext,
    artifact_id: str,
    record_kind: str,
    content: str,
    inputs: list[VersionRef | EntityRef],
) -> ArtifactRefOut:
    """Unchanged content returns the current version; changed content makes version n+1.

    A stale latest version is not current, so the same content saved again after a recheck is
    version n+1: the work was checked again and is valid, and the stale mark does not carry over.
    """
    inputs = list(dict.fromkeys([*inputs, *ctx.lineage]))  # explicit first, then what was read
    content_hash = hashlib.sha256(content.encode()).hexdigest()
    latest = await store.get(ctx.user_id, artifact_id)
    if (
        latest is not None
        and latest.content_hash == content_hash
        and latest.status is ArtifactStatus.CURRENT
    ):
        return ArtifactRefOut(artifact_id=artifact_id, version=latest.version)
    version = 1 if latest is None else latest.version + 1
    await store.save(
        ArtifactRecord(
            artifact_id=artifact_id,
            version=version,
            kind=record_kind,
            user_id=ctx.user_id,
            content=content,
            content_hash=content_hash,
            inputs=inputs,
            created_at=clock.now(),
        )
    )
    return ArtifactRefOut(artifact_id=artifact_id, version=version)


class EvidenceExcerpt(ToolHandler[ExcerptIn, ExcerptOut]):
    name = "evidence.excerpt"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: ExcerptIn) -> ExcerptOut:
        try:
            text = self._world.source_text(args.source_id)
        except NotFound as exc:  # includes search-result ids and pages that failed to fetch
            raise ToolFailure(f"not a source: {exc}. Fetch the page first.") from exc
        if not args.quote or args.quote not in text:
            raise ToolFailure("quote is not in the source text, byte for byte")
        digest = stable_hash(
            [args.source_id, args.quote, hashlib.sha256(text.encode()).hexdigest()]
        )
        return ExcerptOut(excerpt_id="exc_" + digest[:16])


class ArtifactsSave(ToolHandler[SaveArtifactIn, ArtifactRefOut]):
    name = "artifacts.save"

    def __init__(self, store: ArtifactStore, clock: Clock) -> None:
        self._store = store
        self._clock = clock

    async def handle(self, ctx: StepContext, args: SaveArtifactIn) -> ArtifactRefOut:
        return await save_version(
            self._store,
            self._clock,
            ctx,
            artifact_id_for(ctx, args.kind),
            args.kind,
            args.content,
            args.inputs,
        )


class ArtifactsGet(ToolHandler[GetArtifactIn, ArtifactOut]):
    name = "artifacts.get"

    def __init__(self, store: ArtifactStore) -> None:
        self._store = store

    async def handle(self, ctx: StepContext, args: GetArtifactIn) -> ArtifactOut:
        if (args.artifact_id is None) == (args.kind is None):
            raise ToolFailure("give exactly one of artifact_id and kind")
        wanted = args.artifact_id or artifact_id_for(ctx, str(args.kind))
        row = await self._store.get(ctx.user_id, wanted, args.version)
        if row is None:
            raise ToolFailure(f"no artifact {args.artifact_id or args.kind}")
        return ArtifactOut(
            artifact_id=row.artifact_id, version=row.version, kind=row.kind, content=row.content
        )
