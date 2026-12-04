"""Read tools and the pure helper, all over FixtureWorld."""

from __future__ import annotations

import hashlib
import re

from harness.adapters.tools.base import ToolHandler
from harness.adapters.tools.rows import Cell, RowsOut, cell_text
from harness.adapters.tools.world import FixtureWorld, page_source_id, patent_text
from harness.domain.context import StepContext
from harness.domain.errors import ToolFailure
from harness.domain.tools import (
    DocOut,
    IdIn,
    ItemsOut,
    PageOut,
    PatentDocOut,
    QueryIn,
    ResolveIn,
    ResolveOut,
    UrlIn,
)
from harness.domain.types import Unknown

_LEGAL_SUFFIXES = {"inc", "ltd", "llc", "gmbh", "corp", "co"}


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


class ProductsSearch(ToolHandler[QueryIn, ItemsOut]):
    """Search results are leads only: a snippet is never evidence, so no source id is returned."""

    name = "products.search"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: QueryIn) -> ItemsOut:
        hits = [h for h in self._world.search_hits() if _matches(args.query, h.title + h.snippet)]
        return ItemsOut(
            items=[
                {"result_id": h.result_id, "title": h.title, "url": h.url, "snippet": h.snippet}
                for h in hits
            ]
        )


def _row_text(row: dict[str, Cell]) -> str:
    return " ".join(cell_text(v) for v in row.values())


class RowSearch(ToolHandler[QueryIn, RowsOut]):
    """reviews.query and keywords.query: typed rows; a null in the file comes back as Unknown."""

    output_model = RowsOut

    def __init__(self, world: FixtureWorld, name: str, folder: str, key: str) -> None:
        self.name = name
        self._world = world
        self._folder = folder
        self._key = key

    async def handle(self, ctx: StepContext, args: QueryIn) -> RowsOut:
        rows = self._world.rows(self._folder, self._key)
        return RowsOut(items=[r for r in rows if _matches(args.query, _row_text(r))])


class PagesFetch(ToolHandler[UrlIn, PageOut]):
    name = "pages.fetch"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: UrlIn) -> PageOut:
        entry = self._world.page_index().get(args.url)
        if entry is None:
            raise ToolFailure(f"no such page: {args.url}")
        if entry.fails_with is not None:
            raise ToolFailure(f"fetch failed for {args.url}: {entry.fails_with}")
        text = self._world.page_text(entry)
        return PageOut(
            source_id=page_source_id(args.url),
            content_hash=hashlib.sha256(text.encode()).hexdigest(),
            text=text,
        )


def _company_key(name: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", name.casefold()) if w not in _LEGAL_SUFFIXES]
    return words[0] if words else name.casefold()


class CompaniesResolve(ToolHandler[ResolveIn, ResolveOut]):
    """Merge names that start with the same word (case, punctuation and legal suffix ignored).

    The first spelling given wins. This is a fixture heuristic, not entity resolution.
    """

    name = "companies.resolve"

    async def handle(self, ctx: StepContext, args: ResolveIn) -> ResolveOut:
        seen: dict[str, str] = {}
        for raw in args.names:
            seen.setdefault(_company_key(raw), raw.strip())
        return ResolveOut(companies=list(seen.values()))


class PatentsSearch(ToolHandler[QueryIn, ItemsOut]):
    name = "patents.search"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: QueryIn) -> ItemsOut:
        items: list[dict[str, str]] = []
        for p in self._world.patents():
            records = self._world.status_records(p.publication_id)
            if _matches(args.query, patent_text(p, records)):
                items.append(_summary(self._world, p.publication_id))
        return ItemsOut(items=items)


def _summary(world: FixtureWorld, publication_id: str) -> dict[str, str]:
    p = world.patent(publication_id)
    item = {
        "id": p.publication_id,
        "family": p.family_id,
        "status": p.status_wording,
        "title": p.title,
    }
    if p.source_url:  # a publication with no URL has no key: the skill records it as Unknown
        item["source_url"] = p.source_url
    records = world.status_records(publication_id)
    if records:  # conflicting registers stay visible
        item["status_records"] = "; ".join(
            f"{r.status_wording} ({r.register_name}, as of {r.as_of})" for r in records
        )
    return item


class PatentsFetch(ToolHandler[IdIn, DocOut]):
    name = "patents.fetch"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: IdIn) -> PatentDocOut:
        p = self._world.patent(args.id)
        url = p.source_url or Unknown(reason="the publication record has no URL")
        return PatentDocOut(
            id=args.id,
            text=patent_text(p, self._world.status_records(args.id)),
            source_url=url,
        )


class PatentsFamily(ToolHandler[IdIn, ItemsOut]):
    name = "patents.family"

    def __init__(self, world: FixtureWorld) -> None:
        self._world = world

    async def handle(self, ctx: StepContext, args: IdIn) -> ItemsOut:
        family = self._world.patent(args.id).family_id
        members = [p for p in self._world.patents() if p.family_id == family]
        return ItemsOut(items=[_summary(self._world, p.publication_id) for p in members])
