"""What a saved document is: a small JSON header and the Markdown, stored as one artifact."""

from __future__ import annotations

from pydantic import BaseModel

KIND = "document"  # the artifact kind of every document
LANDSCAPE, MEMO, PACKET = "competitor-landscape", "invention-review-memo", "counsel-packet"


class DocumentHeader(BaseModel):
    title: str
    agent: str
    doc_kind: str  # LANDSCAPE, MEMO or PACKET
    subject: str | None  # the invention a packet covers
    description: str
    slug: str  # the file name without its version: competitor-landscape, counsel-packet-INV-1
    sources: list[str]  # id@version of every artifact the document was built from


class DocumentBody(BaseModel):
    header: DocumentHeader
    markdown: str


class DocumentCard(BaseModel):
    """What the chat shows for one document: a card with Open and Download."""

    artifact_id: str
    version: int
    title: str
    description: str
    doc_kind: str
    subject: str | None
    agent: str
    status: str
    filename: str
    changed: bool  # a new version was saved by this build


def filename(slug: str, version: int) -> str:
    return f"{slug}-v{version}.md"
