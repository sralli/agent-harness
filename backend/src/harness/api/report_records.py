"""Readers for the saved artifacts a report is built from. Only what a record says is used."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from harness.domain.labels import artifact_label
from harness.domain.records import ArtifactRecord
from harness.domain.types import VersionRef
from harness.ports import ArtifactStore

type Json = Any  # Any: stored artifact JSON, validated by the models below


class Loose(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Excerpted(Loose):
    company: str | None = None
    field: str = ""
    kind: str = "fact"
    value: str | None = None
    excerpt: str | None = None
    excerpt_id: str | None = None
    source_id: str | None = None
    reason: str | None = None
    note: str | None = None
    review_ids: list[str] = []  # noqa: RUF012
    against_excerpt_id: str | None = None


class Conflict(Loose):
    company: str
    field: str
    values: list[Excerpted]


class TypedFindings(Loose):
    findings: list[Excerpted] = []  # noqa: RUF012
    conflicts: list[Conflict] = []  # noqa: RUF012


class PageRef(Loose):
    source_id: str | None = None
    url: str | None = None
    status: str = ""
    reason: str | None = None


class PageCheck(Loose):
    name: str
    status: str = ""
    pages: list[PageRef] = []  # noqa: RUF012


class Review(Loose):
    review_id: str
    date: str | None = None
    product: str = ""
    region: str = ""
    text: str = ""


class Theme(Loose):
    theme: str
    kind: str = "inference"
    summary: str = ""
    note: str = ""
    reviews: list[Review] = []  # noqa: RUF012


class Maybe(Loose):
    kind: str
    reason: str | None = None


class Keyword(Loose):
    keyword: str
    geography: str = ""
    monthly_searches: Maybe | None = None


class Voice(Loose):
    review_findings: list[Theme] = []  # noqa: RUF012
    keyword_findings: list[Keyword] = []  # noqa: RUF012
    keyword_note: str = ""


class Member(Loose):
    publication_id: str
    title: str = ""
    publication_date: str | None = None
    source_url: Json = None
    independent_claims: list[str] = []  # noqa: RUF012
    status_conflict: bool = False
    status_records: list[str] = []  # noqa: RUF012


class Family(Loose):
    family_id: str
    members: list[Member] = []  # noqa: RUF012


class PriorArt(Loose):
    families: list[Family] = []  # noqa: RUF012


class Recommendation(Loose):
    candidate: str
    action: str
    closest_family: str | None = None
    features_close: int | None = None
    features_total: int | None = None
    cites: list[str] = []  # noqa: RUF012


class Recommendations(Loose):
    recommendations: list[Recommendation] = []  # noqa: RUF012
    unverified_publications: list[str] = []  # noqa: RUF012


class GapQuestion(Loose):
    candidate: str
    field: str = ""
    ask_of: str = ""
    source_line: str | None = None


class GapQuestions(Loose):
    questions: list[GapQuestion] = []  # noqa: RUF012


class InventionRecord(Loose):
    invention_id: str
    title: str = ""
    problem: str = ""
    source: str = ""
    note_version: int | None = None
    note_date: str | None = None


class RunRecords:
    """The newest saved version of each artifact kind a run listed in its refs."""

    def __init__(self, rows: dict[str, ArtifactRecord]) -> None:
        self._rows = rows

    @classmethod
    async def load(cls, artifacts: ArtifactStore, user_id: UUID, refs: list[str]) -> RunRecords:
        rows: dict[str, ArtifactRecord] = {}
        for ref in refs:
            ident, _, version = ref.rpartition("@")
            row = await artifacts.get(user_id, ident, int(version)) if version.isdigit() else None
            if row is not None and (row.kind not in rows or row.version >= rows[row.kind].version):
                rows[row.kind] = row
        return cls(rows)

    def ref(self, kind: str) -> str | None:
        row = self._rows.get(kind)
        return str(VersionRef(id=row.artifact_id, version=row.version)) if row else None

    def named_ref(self, kind: str) -> str | None:
        """A plain name with the version, e.g. `Competitor matrix (art_x@1)`."""
        row = self._rows.get(kind)
        ref = self.ref(kind)
        if row is None or ref is None:
            return None
        return f"{artifact_label(row.kind, row.content).name} ({ref})"

    def get[T: BaseModel](self, kind: str, model: type[T]) -> T | None:
        """The parsed content, or None when the run saved none or it does not match the shape."""
        row = self._rows.get(kind)
        if row is None:
            return None
        try:
            return TypeAdapter(model).validate_json(row.content)
        except ValidationError:
            return None

    def get_list[T: BaseModel](self, kind: str, model: type[T]) -> list[T]:
        """The parsed list a run saved as one JSON array, or an empty list."""
        row = self._rows.get(kind)
        if row is None:
            return []
        try:
            items = TypeAdapter(list[Any]).validate_json(row.content)
            return [model.model_validate(item) for item in items]
        except ValidationError:
            return []

    def inventions(self) -> list[tuple[str, InventionRecord]]:
        """Each invention record with its artifact ref."""
        found: list[tuple[str, InventionRecord]] = []
        for kind in sorted(k for k in self._rows if k.startswith("invention-record-")):
            record = self.get(kind, InventionRecord)
            ref = self.ref(kind)
            if record is not None and ref is not None:
                found.append((ref, record))
        return found
