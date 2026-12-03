"""Reads the fixture folder. Files are read on every call, so replacing one changes the next
answer. Nothing is cached.

Layout (JSON unless noted):
  docs/<id>.md              documents
  products.json             [{id, name, vendor, summary}]
  pages/index.json          {url: {"file": "<name>.html", "fails": bool}}
  pages/<name>.html
  companies.json            {"aliases": {"<alias>": "<canonical name>"}}
  reviews.json, keywords.json   [{...}]
  patents/<id>.json         {id, family, status, title, independent_claims: [str]}
  forms/<template>.json     {"fields": [{"name", "required", "needs_counsel"}]}
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from harness.domain.errors import NotFound


def page_source_id(url: str) -> str:
    return "src_" + hashlib.sha256(url.encode()).hexdigest()[:12]


class PatentDoc(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    family: str
    status: str
    title: str
    independent_claims: list[str]


class FormField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    required: bool = True
    needs_counsel: bool = False


class PageEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: str
    fails: bool = False


class FixtureWorld:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _json(self, rel: str) -> Any:  # noqa: ANN401  # Any: JSON document, shape set by caller
        path = self._root / rel
        if not path.is_file():
            raise NotFound(f"fixture {rel}")
        return json.loads(path.read_text())

    def doc_ids(self) -> list[str]:
        return sorted(p.stem for p in (self._root / "docs").glob("*.md"))

    def doc(self, doc_id: str) -> str:
        path = self._root / "docs" / f"{doc_id}.md"
        if not path.is_file():
            raise NotFound(f"document {doc_id}")
        return path.read_text()

    def rows(self, name: str) -> list[dict[str, str]]:
        raw: list[dict[str, Any]] = self._json(f"{name}.json")  # Any: JSON rows
        return [{k: str(v) for k, v in row.items()} for row in raw]

    def aliases(self) -> dict[str, str]:
        raw: dict[str, dict[str, str]] = self._json("companies.json")
        return raw["aliases"]

    def page_index(self) -> dict[str, PageEntry]:
        raw: dict[str, dict[str, Any]] = self._json("pages/index.json")  # Any: JSON
        return {url: PageEntry.model_validate(e) for url, e in raw.items()}

    def page_text(self, entry: PageEntry) -> str:
        return (self._root / "pages" / entry.file).read_text()

    def patents(self) -> list[PatentDoc]:
        files = sorted((self._root / "patents").glob("*.json"))
        return [PatentDoc.model_validate(json.loads(p.read_text())) for p in files]

    def patent(self, patent_id: str) -> PatentDoc:
        for p in self.patents():
            if p.id == patent_id:
                return p
        raise NotFound(f"patent {patent_id}")

    def form_fields(self, template: str) -> list[FormField]:
        raw: dict[str, list[dict[str, Any]]] = self._json(f"forms/{template}.json")  # Any: JSON
        return [FormField.model_validate(f) for f in raw["fields"]]

    def source_text(self, source_id: str) -> str:
        """Text behind a source id: a fetched page (src_<hash of url>), a document or a patent."""
        for url, entry in self.page_index().items():
            if page_source_id(url) == source_id and not entry.fails:
                return self.page_text(entry)
        if source_id in self.doc_ids():
            return self.doc(source_id)
        for p in self.patents():
            if p.id == source_id:
                return patent_text(p)
        raise NotFound(f"source {source_id}")


def patent_text(p: PatentDoc) -> str:
    claims = "\n".join(f"{i}. {c}" for i, c in enumerate(p.independent_claims, 1))
    head = f"{p.id}\nTitle: {p.title}\nStatus: {p.status}\nFamily: {p.family}"
    return f"{head}\n\nIndependent claims:\n{claims}\n"
