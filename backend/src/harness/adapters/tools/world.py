"""Reads the WP07 fixture folder (backend/fixtures). Files are read on every call, so replacing
one changes the next answer. Nothing is cached.

Layout used (see fixtures/README.md):
  search/results.json      {queries: {query: [{result_id, title, url, snippet, file}]}}
  competitors/, alternatives/   page files (.html, .md) and *.json with a `fetch` block
  reviews/reviews.json     {reviews: [...]}        keywords/keywords.json  {keywords: [...]}
  patents/publications.json {families, publications}   patents/legal_status.json {records}
  templates/*.json         {template_id, fields: [{name, required, counsel_confirm}]}
  notes/ people/ history/ venture/ alternatives/   documents for docs.list and docs.read
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from harness.adapters.tools.rows import Cell, to_cell
from harness.domain.errors import NotFound, ToolFailure

DOC_DIRS = ("notes", "people", "history", "venture", "alternatives")


def page_source_id(url: str) -> str:
    return "src_" + hashlib.sha256(url.encode()).hexdigest()[:12]


class PatentDoc(BaseModel):
    model_config = ConfigDict(extra="ignore")
    publication_id: str
    family_id: str
    title: str
    publication_date: str
    status_wording: str
    abstract: str
    independent_claims: list[str]


class StatusRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    publication_id: str
    register_name: str = Field(alias="register")
    status_wording: str
    as_of: str


class FormField(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    required: bool = True
    counsel_confirm: bool = False


class PageEntry(BaseModel):
    """One fetchable URL. `fails_with` is set when the fixture says the fetch returns an error."""

    url: str
    file: str
    fails_with: str | None = None


class SearchHit(BaseModel):
    model_config = ConfigDict(extra="ignore")
    result_id: str
    title: str
    url: str
    snippet: str
    file: str


def _read_json(path: Path) -> Any:  # noqa: ANN401  # Any: JSON document, shape set by the caller
    return json.loads(path.read_text(encoding="utf-8"))


def _need(doc: object, key: str, where: str) -> Any:  # noqa: ANN401  # Any: JSON value at `key`
    """doc[key], or a typed failure when the fixture file has the wrong shape."""
    if not isinstance(doc, dict) or key not in doc:
        raise ToolFailure(f"fixture {where} has no {key!r}")
    return doc[key]  # pyright: ignore[reportUnknownVariableType]


class FixtureWorld:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _json(self, rel: str) -> Any:  # noqa: ANN401  # Any: JSON document
        path = self._root / rel
        if not path.is_file():
            raise NotFound(f"fixture {rel}")
        return _read_json(path)

    # documents
    def doc_ids(self) -> list[str]:
        found = [
            p.relative_to(self._root).with_suffix("").as_posix()
            for d in DOC_DIRS
            for p in (self._root / d).glob("*")
            if p.suffix in (".md", ".json")
        ]
        return sorted(found)

    def doc(self, doc_id: str) -> str:
        if doc_id not in self.doc_ids():
            raise NotFound(f"document {doc_id}")
        for suffix in (".md", ".json"):
            path = self._root / (doc_id + suffix)
            if path.is_file():
                return path.read_text(encoding="utf-8")
        raise NotFound(f"document {doc_id}")

    # search, pages
    def search_hits(self) -> list[SearchHit]:
        raw: dict[str, Any] = self._json("search/results.json")  # Any: JSON
        queries: dict[str, list[Any]] = _need(raw, "queries", "search/results.json")  # Any: JSON
        hits = [SearchHit.model_validate(r) for rows in queries.values() for r in rows]
        return sorted({h.result_id: h for h in hits}.values(), key=lambda h: h.result_id)

    def page_index(self) -> dict[str, PageEntry]:
        """Every URL the fixtures know: search results, plus competitor json with a fetch block."""
        index = {h.url: PageEntry(url=h.url, file=h.file) for h in self.search_hits()}
        for path in sorted((self._root / "competitors").glob("*.json")):
            doc: dict[str, Any] = _read_json(path)  # Any: JSON
            rel = path.relative_to(self._root).as_posix()
            if "fetch" in doc and "url" in doc:
                fetch: dict[str, Any] = doc["fetch"]  # Any: JSON
                status = int(_need(fetch, "status", rel))
                fails = None if status == 200 else f"HTTP {status}: {fetch.get('error', 'error')}"
                index[doc["url"]] = PageEntry(url=doc["url"], file=rel, fails_with=fails)
        return index

    def page_text(self, entry: PageEntry) -> str:
        path = self._root / entry.file
        if path.suffix == ".json":
            fetch = _need(_read_json(path), "fetch", entry.file)
            body = _need(fetch, "body", entry.file)
            if not isinstance(body, str):  # a missing or unverified body is not page text
                raise ToolFailure(f"page {entry.url} has no text to cite")
            return body
        return path.read_text(encoding="utf-8")

    # rows
    def rows(self, folder: str, key: str) -> list[dict[str, Cell]]:
        rel = f"{folder}/{folder}.json"
        rows: list[dict[str, Any]] = _need(self._json(rel), key, rel)  # Any: JSON
        return [{k: to_cell(v) for k, v in row.items()} for row in rows]

    # patents
    def patents(self) -> list[PatentDoc]:
        rel = "patents/publications.json"
        pubs: list[Any] = _need(self._json(rel), "publications", rel)  # Any: JSON
        return [PatentDoc.model_validate(p) for p in pubs]

    def patent(self, publication_id: str) -> PatentDoc:
        for p in self.patents():
            if p.publication_id == publication_id:
                return p
        raise NotFound(f"patent {publication_id}")

    def status_records(self, publication_id: str) -> list[StatusRecord]:
        rel = "patents/legal_status.json"
        records: list[Any] = _need(self._json(rel), "records", rel)  # Any: JSON
        return [
            r
            for r in (StatusRecord.model_validate(x) for x in records)
            if r.publication_id == publication_id
        ]

    # forms
    def form_fields(self, template: str) -> list[FormField]:
        rel = f"templates/{template}.json"
        fields: list[Any] = _need(self._json(rel), "fields", rel)  # Any: JSON
        return [FormField.model_validate(f) for f in fields]

    def source_text(self, source_id: str) -> str:
        """Text behind a source id: a successfully fetched page, a document or a patent.

        Search results (snippets, product summaries) are not sources.
        """
        for url, entry in self.page_index().items():
            if page_source_id(url) == source_id:
                if entry.fails_with is not None:
                    raise NotFound(f"source {source_id}: the page failed to fetch")
                return self.page_text(entry)
        if source_id in self.doc_ids():
            return self.doc(source_id)
        for p in self.patents():
            if p.publication_id == source_id:
                return patent_text(p, self.status_records(p.publication_id))
        raise NotFound(f"source {source_id}")


def patent_text(p: PatentDoc, statuses: list[StatusRecord]) -> str:
    claims = "\n".join(f"- {c}" for c in p.independent_claims)
    seen = "; ".join(f"{s.status_wording} ({s.register_name}, as of {s.as_of})" for s in statuses)
    head = f"{p.publication_id}\nTitle: {p.title}\nFamily: {p.family_id}"
    head += f"\nPublished: {p.publication_date}"
    status = f"Status: {p.status_wording}" + (f"\nStatus records: {seen}" if seen else "")
    return f"{head}\n{status}\n\nAbstract: {p.abstract}\n\nIndependent claims:\n{claims}\n"
