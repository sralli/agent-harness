"""Writes each saved document as a Markdown file under a per-user, per-document folder."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from harness.domain.errors import PermissionDenied


class OutputWriter:
    """`<root>/<user id>/<document id>/<file name>`. The file is the same text the download
    endpoint returns. The document id belongs to one thread, so two threads never share a file."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def write(self, user_id: UUID, document_id: str, name: str, text: str) -> Path:
        folder = (self._root / str(user_id) / document_id).resolve()
        path = (folder / name).resolve()
        if folder.parent.parent != self._root or not path.is_relative_to(folder):
            raise PermissionDenied(f"{name} would be written outside the document's folder")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path
