"""Markdown pieces the document builders share: tables, quotes and the numbered source list."""

from __future__ import annotations

import re
from collections.abc import Sequence

UNKNOWN = "Unknown"
_SPACES = re.compile(r"\s+")
_BARE_ID = re.compile(r"[ \t]*\b(?:F\d+|src_[0-9a-f]+|exc_[0-9a-f]+)\b")
_FINDING_MARK = re.compile(r"[ \t]*\[(F\d+(?:\s*,\s*F\d+)*)\]")


def one_line(text: str | None) -> str:
    return _SPACES.sub(" ", text or "").strip()


def upper_first(text: str) -> str:
    """The first character in capitals and the rest as written, so ids such as R-04 survive."""
    return text[:1].upper() + text[1:]


_LEADING_MARK = re.compile(r"^(#|>|[-*+]|\d+[.)])")


def inert(text: str) -> str:
    """Words from outside as one paragraph line that cannot open a heading, list or quote."""
    line = one_line(text)
    return _LEADING_MARK.sub(lambda m: "\\" + m.group(1), line)


def phrase(text: str | None) -> str:
    """A sentence fragment as a table phrase: one line, a capital, no trailing ; or ."""
    return upper_first(one_line(text).rstrip(";. "))


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def as_recorded(text: str | None) -> str:
    """A disclosure's detail as the record states it, without a sentence that counts years from
    the date: the documents record events and pick no deadline."""
    parts = _SENTENCE_END.split(one_line(text))
    return " ".join(p for p in parts if "year after" not in p.lower())


def cell(text: str | None) -> str:
    """A table cell: one line, pipes escaped, a stand-in word for a missing value."""
    return one_line(text).replace("|", "\\|") or UNKNOWN


def table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return [*lines, ""]


def quote(text: str, attribution: str) -> list[str]:
    return [f"> “{one_line(text)}”", ">", f"> {one_line(attribution)}", ""]


class SourceList:
    """The numbered sources a document cites. A key (a source id, a review id, an artifact ref)
    keeps its number, so the same source is cited by the same [n] everywhere."""

    def __init__(self) -> None:
        self._numbers: dict[str, int] = {}
        self._rows: list[tuple[str, str, str | None, str | None]] = []

    def mark(self, key: str, title: str, url: str | None = None, date: str | None = None) -> str:
        number = self._numbers.get(key)
        if number is None:
            number = len(self._rows) + 1
            self._numbers[key] = number
            self._rows.append((key, title, url, date))
        return f"[{number}]"

    def marks(self, keys: Sequence[str]) -> str:
        return " ".join(m for k in keys if (m := self.known(k)))

    def known(self, key: str) -> str:
        number = self._numbers.get(key)
        return f"[{number}]" if number is not None else ""

    def render(self) -> list[str]:
        lines = ["## Sources", ""]
        if not self._rows:
            return [*lines, "No sources were recorded.", ""]
        for number, (key, title, url, date) in enumerate(self._rows, start=1):
            parts = [one_line(title), f"id {key}", f"URL {url}" if url else "URL not recorded"]
            parts.append(f"date {date}" if date else "date not recorded")
            lines.append(f"{number}. " + ", ".join(parts))
        return [*lines, ""]


def with_markers(text: str, cites: dict[str, list[str]], sources: SourceList) -> str:
    """Model words with each [F2] turned into the document's own [n] markers (none if that
    finding has no source in this document). The ids the model was given are the only ones kept."""

    def swap(m: re.Match[str]) -> str:
        marks: list[str] = []
        for fid in re.findall(r"F\d+", m.group(1)):
            marks += [x for k in cites.get(fid, []) if (x := sources.known(k))]
        return " " + " ".join(dict.fromkeys(marks)) if marks else ""

    swapped = _FINDING_MARK.sub(swap, text)
    return _BARE_ID.sub("", swapped).replace("  ", " ").strip()
