"""Writes each saved document as a Markdown file under a per-user folder."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID


class OutputWriter:
    """`<root>/<user id>/<file name>`. The file is the same text the download endpoint returns."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def write(self, user_id: UUID, name: str, text: str) -> Path:
        folder = self._root / str(user_id)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_text(text, encoding="utf-8")
        return path
