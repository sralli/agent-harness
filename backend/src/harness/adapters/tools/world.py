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
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictInt, TypeAdapter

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
    source_url: str | None = None  # where the publication is published; None when not given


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


class _SearchFile(BaseModel):
    queries: dict[str, list[SearchHit]]


class _PublicationsFile(BaseModel):
    publications: list[PatentDoc]


class _StatusFile(BaseModel):
    records: list[StatusRecord]


class _TemplateFile(BaseModel):
    fields: list[FormField]


class _FetchBlock(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: StrictInt
    error: str | None = None
    body: JsonValue = None


class _CompetitorFile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str
    fetch: _FetchBlock


_FILE = TypeAdapter(dict[str, JsonValue])
_ROWS = TypeAdapter(list[dict[str, JsonValue]])


class FixtureWorld:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _load[M: BaseModel](self, rel: str, model: type[M]) -> M:
        """Read a fixture file through a model: a wrong shape is a ValidationError, which the
        toolbox turns into a typed failure."""
        path = self._root / rel
        if not path.is_file():
            raise NotFound(f"fixture {rel}")
        return model.model_validate_json(path.read_text(encoding="utf-8"))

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
        file = self._load("search/results.json", _SearchFile)
        hits = [h for rows in file.queries.values() for h in rows]
        return sorted({h.result_id: h for h in hits}.values(), key=lambda h: h.result_id)

    def page_index(self) -> dict[str, PageEntry]:
        """Every URL the fixtures know: search results, plus competitor json with a fetch block."""
        index = {h.url: PageEntry(url=h.url, file=h.file) for h in self.search_hits()}
        for path in sorted((self._root / "competitors").glob("*.json")):
            rel = path.relative_to(self._root).as_posix()
            raw = TypeAdapter(JsonValue).validate_json(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not ({"url", "fetch"} & raw.keys()):
                continue  # not a page record (a note, say); it cannot break unrelated fetches
            doc = _CompetitorFile.model_validate(raw)
            status = doc.fetch.status
            fails = None if status == 200 else f"HTTP {status}: {doc.fetch.error or 'error'}"
            index[doc.url] = PageEntry(url=doc.url, file=rel, fails_with=fails)
        return index

    def page_text(self, entry: PageEntry) -> str:
        if entry.file.endswith(".json"):
            body = self._load(entry.file, _CompetitorFile).fetch.body
            if not isinstance(body, str) or not body.strip():  # missing, empty or unverified
                raise ToolFailure(f"page {entry.url} has no text to cite")
            return body
        path = self._root / entry.file
        if not path.is_file():
            raise NotFound(f"fixture {entry.file}")
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            raise ToolFailure(f"page {entry.url} has no text to cite")
        return text

    # rows
    def rows(self, folder: str, key: str) -> list[dict[str, Cell]]:
        rel = f"{folder}/{folder}.json"
        path = self._root / rel
        if not path.is_file():
            raise NotFound(f"fixture {rel}")
        file = _FILE.validate_json(path.read_text(encoding="utf-8"))
        if key not in file:
            raise ToolFailure(f"fixture {rel} has no {key!r}")
        rows = _ROWS.validate_python(file[key])  # a non-list or non-object row is a ValidationError
        return [{k: to_cell(v) for k, v in row.items()} for row in rows]

    # patents
    def patents(self) -> list[PatentDoc]:
        return self._load("patents/publications.json", _PublicationsFile).publications

    def patent(self, publication_id: str) -> PatentDoc:
        for p in self.patents():
            if p.publication_id == publication_id:
                return p
        raise NotFound(f"patent {publication_id}")

    def status_records(self, publication_id: str) -> list[StatusRecord]:
        records = self._load("patents/legal_status.json", _StatusFile).records
        return [r for r in records if r.publication_id == publication_id]

    # forms
    def form_fields(self, template: str) -> list[FormField]:
        return self._load(f"templates/{template}.json", _TemplateFile).fields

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
