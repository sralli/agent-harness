"""Readers for the saved artifacts the documents are built from; only what a record says."""

from __future__ import annotations

from harness.api.report_records import Loose


class Cell(Loose):
    state: str = ""
    value: str | None = None
    excerpt: str | None = None
    source_id: str | None = None
    reason: str | None = None
    values: list[Cell] = []  # noqa: RUF012  # a conflict keeps every side


class MatrixRow(Loose):
    company: str
    product: Cell = Cell()
    region: Cell = Cell()
    price: Cell = Cell()
    claim: Cell = Cell()
    sensing: Cell = Cell()


class MatrixSource(Loose):
    source_id: str | None = None
    url: str | None = None


class Matrix(Loose):
    rows: list[MatrixRow] = []  # noqa: RUF012
    sources: list[MatrixSource] = []  # noqa: RUF012


class Scope(Loose):
    segment: Cell = Cell()
    geography: Cell = Cell()
    boundary: Cell = Cell()


class Experiment(Loose):
    design: str = ""
    label: str = ""
    thresholds: dict[str, float | int | str] = {}  # noqa: RUF012
    thresholds_are: str = ""
    hypothesis: str = ""
    measure: str = ""
    support_if: str = ""
    against_if: str = ""
    otherwise: str = ""


class Volume(Loose):
    kind: str = ""
    value: float | None = None
    reason: str | None = None


class KeywordRow(Loose):
    keyword: str
    keyword_id: str = ""
    geography: str = ""
    period: str = ""
    unit: str = ""
    monthly_searches: Volume | None = None


class ReviewTheme(Loose):
    theme: str
    summary: str = ""
    note: str = ""
    reviews: list[dict[str, str]] = []  # noqa: RUF012


class VoiceDoc(Loose):
    keyword_findings: list[KeywordRow] = []  # noqa: RUF012
    keyword_note: str = ""
    review_count_total: int | None = None
    review_count_unique: int | None = None
    review_findings: list[ReviewTheme] = []  # noqa: RUF012


class Disclosure(Loose):
    disclosure_id: str = ""
    date: str = ""
    kind: str = ""
    venue: str = ""
    detail: str = ""


class Contributor(Loose):
    name: str = ""
    affiliation: str = ""
    kind: str = ""


class BusinessPriority(Loose):
    """The venture's own rank and reason; an unknown one carries `kind` and `reason` only."""

    rank: int | None = None
    of: int | None = None
    reason: str = ""


class Invention(Loose):
    invention_id: str
    title: str = ""
    problem: str = ""
    mechanism: str = ""
    alternatives: str = ""
    source: str = ""
    note_version: int | None = None
    note_date: str | None = None
    contributors: list[Contributor] = []  # noqa: RUF012
    business_priority: BusinessPriority = BusinessPriority()
    disclosures: list[Disclosure] = []  # noqa: RUF012
    unknowns: list[object] = []  # noqa: RUF012  # strings or small records; only counted


class FamilyMember(Loose):
    publication_id: str
    title: str = ""
    publication_date: str | None = None
    source_url: str | None = None
    status_wording: str = ""
    status_conflict: bool = False
    status_records: list[str] = []  # noqa: RUF012
    independent_claims: list[str] = []  # noqa: RUF012


class PriorFamily(Loose):
    family_id: str
    members: list[FamilyMember] = []  # noqa: RUF012


class PriorArtDoc(Loose):
    families: list[PriorFamily] = []  # noqa: RUF012


class FeatureCell(Loose):
    state: str = ""
    overlap: float | None = None
    excerpt: str | None = None
    excerpt_source: str | None = None
    reason: str = ""


class FeatureRow(Loose):
    invention_id: str
    feature: str
    cells: dict[str, FeatureCell] = {}  # noqa: RUF012


class FeatureMatrix(Loose):
    rows: list[FeatureRow] = []  # noqa: RUF012


class Advice(Loose):
    candidate: str
    action: str
    closest_family: str | None = None
    features_close: int | None = None
    features_total: int | None = None
    tradeoffs: list[str] = []  # noqa: RUF012
    would_change_if: list[str] = []  # noqa: RUF012
    research_refs: list[str] = []  # noqa: RUF012
    cites: list[str] = []  # noqa: RUF012


class AdviceDoc(Loose):
    recommendations: list[Advice] = []  # noqa: RUF012
    unverified_publications: list[str] = []  # noqa: RUF012


class GapItem(Loose):
    candidate: str
    field: str = ""
    ask_of: str = ""
    source_line: str | None = None


class GapDoc(Loose):
    questions: list[GapItem] = []  # noqa: RUF012


class Selection(Loose):
    candidates: list[str] = []  # noqa: RUF012


class FormEntry(Loose):
    form: str
    ref: str
    fields: dict[str, str] = {}  # noqa: RUF012


class PacketDoc(Loose):
    candidate: str
    readiness: str = ""
    forms: list[FormEntry] = []  # noqa: RUF012


class FormDoc(Loose):
    form: str = ""
    fields: dict[str, str] = {}  # noqa: RUF012


class CounselQuestion(Loose):
    subject: str = ""
    question: str = ""
