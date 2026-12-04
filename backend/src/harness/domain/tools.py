"""The tool catalog: one definition per tool (architecture section 7).

The SDK, docs/tool-schemas.md and the gateway all read CATALOG.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from harness.domain.types import (
    EntityRef,
    Frozen,
    Known,
    ToolKind,
    Unknown,
    Unverified,
    VersionRef,
)


class ToolSpec(Frozen):
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    kind: ToolKind
    safe_to_repeat: bool
    agents: tuple[str, ...]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QueryIn(_Model):
    query: str


class IdIn(_Model):
    id: str


class ItemsOut(_Model):
    items: list[dict[str, str]]


type Scalar = str | int | float | bool
type Cell = Scalar | Known[Scalar] | Unknown | Unverified


class RowsOut(_Model):
    """Typed table rows (reviews, keywords): a missing value is Unknown, never "", 0 or None."""

    items: list[dict[str, Cell]]


class DocOut(_Model):
    id: str
    text: str


class PatentDocOut(DocOut):
    """A publication's text and where it was published (Unknown when the source gives no URL)."""

    source_url: str | Unknown


class UrlIn(_Model):
    url: str


class PageOut(_Model):
    source_id: str
    content_hash: str
    text: str


class ResolveIn(_Model):
    names: list[str]


class ResolveOut(_Model):
    companies: list[str]


class ExcerptIn(_Model):
    source_id: str
    quote: str


class ExcerptOut(_Model):
    excerpt_id: str


class SaveArtifactIn(_Model):
    kind: str
    content: str
    inputs: list[VersionRef | EntityRef] = []


class ArtifactRefOut(_Model):
    artifact_id: str
    version: int


class GetArtifactIn(_Model):
    """Name the artifact by id, or by kind to read your own latest saved artifact of that kind
    (for example the Research run's `competitor-matrix`). Give exactly one."""

    artifact_id: str | None = None
    kind: str | None = None
    version: int | None = None


class ArtifactOut(_Model):
    artifact_id: str
    version: int
    kind: str
    content: str


class FormIn(_Model):
    form: str
    fields: dict[str, str]


class FormOut(_Model):
    form_id: str
    fields: dict[str, str]


class ValidateOut(_Model):
    status: dict[str, str]


class PacketIn(_Model):
    candidate: str


class RequestSendIn(_Model):
    packet_id: str
    version: int
    recipient: str = "counsel"


class ApprovalRequiredOut(_Model):
    """What the door answers once it has raised the approval for the exact action."""

    status: str
    approval_id: str
    fingerprint: str
    recipient: str
    packet: str


def _t(
    name: str,
    desc: str,
    inp: type[BaseModel],
    out: type[BaseModel],
    kind: ToolKind,
    agents: tuple[str, ...],
    repeat: bool = False,
) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=desc,
        input_model=inp,
        output_model=out,
        kind=kind,
        safe_to_repeat=repeat,
        agents=agents,
    )


_BOTH = ("research", "patent")
# Writes any agent whose manifest lists them may use: saving its own work and its own excerpts.
# Every other write and every send needs the catalog to name the agent too.
OPEN_WRITES = frozenset({"artifacts.save", "evidence.excerpt"})
_R, _S, _P, _Q = ToolKind.READ, ToolKind.SAFE_WRITE, ToolKind.PURE_HELPER, ToolKind.REQUEST

CATALOG: dict[str, ToolSpec] = {
    t.name: t
    for t in [
        _t("docs.list", "List documents", QueryIn, ItemsOut, _R, _BOTH, True),
        _t("docs.read", "Read a document", IdIn, DocOut, _R, _BOTH, True),
        _t("products.search", "Search products", QueryIn, ItemsOut, _R, ("research",), True),
        _t(
            "pages.fetch", "Fetch a page and save a source", UrlIn, PageOut, _R, ("research",), True
        ),
        _t(
            "companies.resolve",
            "Merge duplicate company names",
            ResolveIn,
            ResolveOut,
            _P,
            ("research",),
            True,
        ),
        _t("reviews.query", "Query mock reviews", QueryIn, RowsOut, _R, ("research",), True),
        _t("keywords.query", "Query mock keyword data", QueryIn, RowsOut, _R, ("research",), True),
        _t(
            "patents.search", "Search patent publications", QueryIn, ItemsOut, _R, ("patent",), True
        ),
        _t("patents.fetch", "Fetch publication text", IdIn, PatentDocOut, _R, ("patent",), True),
        _t("patents.family", "List family members", IdIn, ItemsOut, _R, ("patent",), True),
        _t("evidence.excerpt", "Save an exact excerpt", ExcerptIn, ExcerptOut, _S, _BOTH),
        _t(
            "artifacts.save", "Save a versioned artifact", SaveArtifactIn, ArtifactRefOut, _S, _BOTH
        ),
        _t("artifacts.get", "Read an artifact", GetArtifactIn, ArtifactOut, _R, _BOTH, True),
        _t("forms.fill", "Fill a structured form", FormIn, FormOut, _S, ("patent",)),
        _t("forms.validate", "Validate form fields", IdIn, ValidateOut, _S, ("patent",)),
        _t("packets.build", "Build a counsel packet", PacketIn, ArtifactRefOut, _S, ("patent",)),
        _t(
            "packets.request_send",
            "Request a send; needs approval",
            RequestSendIn,
            ApprovalRequiredOut,
            _Q,
            ("patent",),
        ),
    ]
}
