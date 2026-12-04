"""The model's short paragraphs for a document, checked before they are used.

The same follow-up call that words the chat overview may return a `summary` and a `meaning`
paragraph. They are accepted only if they mention nothing but the finding and source ids the
call was given, hold no link, image or typed [n] marker, and (for Patent) no legal view. A
paragraph that fails is dropped, and the document uses its own rule-based text instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from harness.api.documents.md import inert
from harness.api.report_models import ReportFinding
from harness.api.report_text import ID_LIKE, LEGAL_WORDS, plain
from harness.domain.decisions import ReportOut

MAX_PARAGRAPH = 1000
TYPED_MARK = re.compile(r"[ \t]*\[\d+\]")  # only the code writes [n]


@dataclass(frozen=True)
class Narrative:
    summary: str | None = None
    meaning: str | None = None
    cites: dict[str, list[str]] = field(default_factory=lambda: dict[str, list[str]]())


def checked(text: str, mentions: list[str], known: set[str], agent: str) -> str | None:
    body = inert(TYPED_MARK.sub("", plain(text)))
    ids = set(ID_LIKE.findall(body)) | set(mentions)
    bad = bool(ids - known) or (agent == "patent" and LEGAL_WORDS.search(body) is not None)
    return body if body and len(body) <= MAX_PARAGRAPH and not bad else None


def validated_narrative(out: ReportOut, findings: list[ReportFinding], agent: str) -> Narrative:
    """The model's paragraphs that pass; an absent or failing one stays None."""
    known = {f.id for f in findings} | {s.id for f in findings for s in f.sources}
    cites = {f.id: [s.id for s in f.sources] for f in findings}
    return Narrative(
        summary=checked(out.summary, out.mentions, known, agent),
        meaning=checked(out.meaning, out.mentions, known, agent),
        cites=cites,
    )
