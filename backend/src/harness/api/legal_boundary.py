"""Runs the `legal-boundary-check` skill's check over the words a report or document shows.

The skill (backend/skills/legal-boundary-check) holds the phrases that give a legal view:
patentability, freedom to operate, claim drafting and deadlines. This loads its pure `check`
function, so there is one list. After the model has written, each sentence of the overview, of
a narrative paragraph and of a document's own text that the check blocks is replaced by a short
line saying so. Quoted source text (blockquotes) and table rows are records of what a source says,
so they are left as they are.
"""

from __future__ import annotations

import importlib.util
import re
from collections.abc import Callable
from pathlib import Path
from typing import cast

SKILL_SCRIPT = Path("legal-boundary-check") / "scripts" / "run.py"
LEFT_OUT = "A sentence that gave a legal view was left out; counsel decides that."
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_RECORD_LINE = re.compile(r"^\s*(>|\|)")


class LegalBoundary:
    def __init__(self, skills_dir: Path) -> None:
        spec = importlib.util.spec_from_file_location(
            "legal_boundary_check", skills_dir / SKILL_SCRIPT
        )
        if spec is None or spec.loader is None:
            raise FileNotFoundError(f"legal-boundary-check skill not found under {skills_dir}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self._check: Callable[[str], dict[str, object]] = module.check

    def blocked(self, text: str) -> bool:
        return self._check(text)["status"] == "blocked"

    def phrases(self, text: str) -> list[str]:
        """The phrases in `text` that give a legal view, for a failure that names them."""
        flags = cast(list[dict[str, str]], self._check(text)["flags"])
        return [f["phrase"] for f in flags]

    def clean(self, text: str) -> str:
        """The text with each blocked sentence replaced by one short line (said once per line)."""
        if not self.blocked(text):
            return text
        kept: list[str] = []
        left_out = False
        for sentence in _SENTENCE.split(text):
            if not self.blocked(sentence):
                kept.append(sentence)
            elif not left_out:
                kept.append(LEFT_OUT)
                left_out = True
        return " ".join(kept)

    def clean_markdown(self, markdown: str) -> str:
        """`clean` over every heading, paragraph and list line; quotes and table rows stay."""
        return "\n".join(
            line if _RECORD_LINE.match(line) else self.clean(line) for line in markdown.split("\n")
        )
