"""Read tools and the pure helper, all over FixtureWorld."""

from __future__ import annotations

import hashlib

from harness.adapters.tools.base import ToolHandler
from harness.adapters.tools.world import FixtureWorld, page_source_id, patent_text
from harness.domain.context import StepContext
from harness.domain.errors import ToolFailure
from harness.domain.tools import (
    DocOut,
    IdIn,
    ItemsOut,
    PageOut,
    QueryIn,
    ResolveIn,
    ResolveOut,
    UrlIn,
)


def _matches(query: str, blob: str) -> bool:
    text = blob.lower()
    return all(tok in text for tok in query.lower().split())


class DocsList(ToolHandler[QueryIn, ItemsOut]):
    name = "docs.list"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: QueryIn) -> ItemsOut:
        ids = [i for i in self._world.doc_ids() if _matches(args.query, self._world.doc(i))]
        return ItemsOut(items=[{"id": i} for i in ids])


class DocsRead(ToolHandler[IdIn, DocOut]):
    name = "docs.read"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: IdIn) -> DocOut:
        return DocOut(id=args.id, text=self._world.doc(args.id))


class RowSearch(ToolHandler[QueryIn, ItemsOut]):
    """products.search, reviews.query and keywords.query: filter a rows file by the query."""

    def __init__(self, world: FixtureWorld, name: str, rows_file: str) -> None:
        self.name = name
        self._world = world
        self._file = rows_file

    async def handle(self, ctx: StepContext, args: QueryIn) -> ItemsOut:
        rows = self._world.rows(self._file)
        return ItemsOut(items=[r for r in rows if _matches(args.query, " ".join(r.values()))])


class PagesFetch(ToolHandler[UrlIn, PageOut]):
    name = "pages.fetch"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: UrlIn) -> PageOut:
        entry = self._world.page_index().get(args.url)
        if entry is None:
            raise ToolFailure(f"no such page: {args.url}")
        if entry.fails:
            raise ToolFailure(f"fetch failed: {args.url}")
        text = self._world.page_text(entry)
        return PageOut(
            source_id=page_source_id(args.url),
            content_hash=hashlib.sha256(text.encode()).hexdigest(),
            text=text,
        )


class CompaniesResolve(ToolHandler[ResolveIn, ResolveOut]):
    name = "companies.resolve"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: ResolveIn) -> ResolveOut:
        aliases = {k.casefold(): v for k, v in self._world.aliases().items()}
        seen: dict[str, None] = {}
        for raw in args.names:
            seen.setdefault(aliases.get(raw.strip().casefold(), raw.strip()), None)
        return ResolveOut(companies=list(seen))


class PatentsSearch(ToolHandler[QueryIn, ItemsOut]):
    name = "patents.search"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: QueryIn) -> ItemsOut:
        hits = [p for p in self._world.patents() if _matches(args.query, patent_text(p))]
        return ItemsOut(
            items=[
                {"id": p.id, "family": p.family, "status": p.status, "title": p.title} for p in hits
            ]
        )


class PatentsFetch(ToolHandler[IdIn, DocOut]):
    name = "patents.fetch"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: IdIn) -> DocOut:
        return DocOut(id=args.id, text=patent_text(self._world.patent(args.id)))


class PatentsFamily(ToolHandler[IdIn, ItemsOut]):
    name = "patents.family"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: IdIn) -> ItemsOut:
        family = self._world.patent(args.id).family
        members = [p for p in self._world.patents() if p.family == family]
        return ItemsOut(
            items=[{"id": p.id, "family": p.family, "status": p.status} for p in members]
        )
