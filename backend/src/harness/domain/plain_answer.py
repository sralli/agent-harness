"""The plain answer at the top of a run report, written from the findings alone.

Both the fake model's report rule and the report's fallback text use it, so the answer reads the
same whichever wrote it. Rows are the report's findings as JSON (`id`, `kind`, `text`, `sources`).
Nothing is added: every number, name and price comes from a finding, and each sentence carries
the [F-id] of the finding it restates. Run counts go in one short last line.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

type Finding = Mapping[str, Any]  # Any: one finding as JSON

KIND_WORDS = {
    "fact": "fact",
    "vendor_claim": "vendor claim",
    "inference": "inference",
    "unknown": "unknown",
    "conflict": "conflict",
}
AWAITING = "awaiting selection"  # a Patent run stopped at the person's choice, not at a fault
STATUS_WORDS = {
    "done": "finished",
    "partial": "stopped with a partial result",
    "blocked": "is blocked",
    "failed": "failed",
    AWAITING: "is waiting for your selection",
}
THEME_LEAD = "Reviewers raise "
STEP_LEAD = ": the suggested next step is "
MAX_THEMES = 3


def _mark(f: Finding) -> str:
    return f"[{f.get('id', '')}]"


def _text(f: Finding) -> str:
    return str(f.get("text", "")).strip()


def counts_line(found: Sequence[Finding]) -> str:
    """ "In all, 19 findings: 1 conflict, 3 facts." The only place the counts appear."""
    counts = Counter(str(f.get("kind", "")) for f in found)
    parts = [f"{n} {KIND_WORDS.get(k, k)}{'s' if n != 1 else ''}" for k, n in counts.items()]
    return f"In all, {len(found)} findings: " + ", ".join(parts) + "."


def sellers(found: Sequence[Finding]) -> str:
    """Who sells it, with the price each page states; two prices on one page are said as two."""
    items: list[str] = []
    for f in found:
        text = _text(f)
        if f.get("kind") == "fact" and " price:" in text:
            company, _, price = text.partition(" price:")
            items.append(f"{company} at {price.strip().rstrip('.')} {_mark(f)}")
        elif f.get("kind") == "conflict" and " shows two different prices:" in text:
            company, _, both = text.partition(" shows two different prices:")
            items.append(f"{company} shows two prices ({both.strip().rstrip('.')}) {_mark(f)}")
    if not items:
        return ""
    unchecked = [
        _text(f).split(":")[0]
        for f in found
        if f.get("kind") == "unknown" and " could not be verified" in _text(f)
    ]
    tail = f" The page of {', '.join(unchecked)} could not be checked." if unchecked else ""
    lead = "Companies already selling it, with the price their pages state: "
    return lead + "; ".join(items) + "." + tail


def complaints(found: Sequence[Finding]) -> str:
    """What customers complain about: each theme with its review count, and the sample caveat."""
    items: list[str] = []
    for f in found:
        text = _text(f)
        if text.startswith(THEME_LEAD) and len(items) < MAX_THEMES:
            theme, _, rest = text.removeprefix(THEME_LEAD).partition(": ")
            count = rest.split(". ")[0].rstrip(".")
            items.append(f"{theme} ({count}) {_mark(f)}")
    if not items:
        return ""
    return (
        "Customers complain about " + ", ".join(items) + ". "
        "That is a small sample; it says nothing about how common each complaint is."
    )


def test_sentence(proposed_test: str | None) -> str:
    if not proposed_test:
        return ""
    body = proposed_test.strip().rstrip(".")
    return (
        f"The proposed test: {body[:1].lower()}{body[1:]}. It is a proposal; nothing measured yet."
    )


def research(found: Sequence[Finding], proposed_test: str | None) -> str:
    parts = [sellers(found), complaints(found), test_sentence(proposed_test)]
    return " ".join(p for p in parts if p)


def patent(found: Sequence[Finding], waiting: bool) -> str:
    """The recommendation per invention first, then what is unsettled."""
    steps: list[str] = []
    for f in found:
        head, sep, rest = _text(f).partition(STEP_LEAD)
        if sep:
            steps.append(f"{head}, {rest.split('.')[0]} {_mark(f)}")
    out: list[str] = []
    if steps:
        out.append("Suggested next step for each invention: " + "; ".join(steps) + ".")
    conflicts = [f for f in found if f.get("kind") == "conflict"]
    if conflicts:
        out.append(
            "The records disagree on "
            + ", ".join(f"{_text(f).split(' has ')[0]} {_mark(f)}" for f in conflicts)
            + "."
        )
    gaps = sum(1 for f in found if f.get("kind") == "unknown")
    if gaps:
        out.append(f"{gaps} details are still missing from the notes.")
    if waiting:
        out.append("The run is waiting for your selection.")
    return " ".join(out)


def answer(
    agent: str, status: str, found: Sequence[Finding], proposed_test: str | None = None
) -> str:
    """The whole overview: the plain answer, a word on how the run ended, then the counts."""
    if not found:
        return f"The {agent} run {STATUS_WORDS.get(status, status)}. It recorded no findings."
    said = (
        patent(found, status == AWAITING) if agent == "patent" else research(found, proposed_test)
    )
    ended = (
        f"The run {STATUS_WORDS.get(status, status)}, so some work may be missing."
        if status not in ("done", AWAITING)
        else ""
    )
    return " ".join(p for p in (said, ended, counts_line(found)) if p)
