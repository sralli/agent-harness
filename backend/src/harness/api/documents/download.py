"""The Markdown file of one saved document, for the download endpoint."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from harness.api.documents.models import KIND, DocumentBody, filename
from harness.domain.errors import NotFound
from harness.ports import ArtifactStore


@dataclass(frozen=True)
class DocumentFile:
    name: str
    text: str


class DocumentDownload:
    def __init__(self, artifacts: ArtifactStore) -> None:
        self._artifacts = artifacts

    async def read(self, user_id: UUID, artifact_id: str, version: int | None) -> DocumentFile:
        row = await self._artifacts.get(user_id, artifact_id, version)
        if row is None or row.kind != KIND:
            raise NotFound(f"document {artifact_id}")
        body = DocumentBody.model_validate_json(row.content)
        return DocumentFile(filename(body.header.slug, row.version), body.markdown)
