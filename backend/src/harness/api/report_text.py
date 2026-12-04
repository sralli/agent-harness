"""The rule-based words of a report: caveats, suggested follow-ups and the fallback overview.

The follow-up model call starts from these suggestions and may rewrite them; when the call fails
or its answer does not validate, these are the report's text, so a report always has them.
"""

from __future__ import annotations

import re
from collections import Counter

from harness.api.report_models import FollowUp, ReportCitation, ReportFinding
from harness.api.report_patent import ACTIONS

MAX_FOLLOW_UPS = 4
AWAITING = "awaiting selection"  # a Patent run stopped at the person's choice, not at a fault
STATUS_WORDS = {
    "done": "finished",
    "partial": "stopped with a partial result",
    "blocked": "is blocked",
    "failed": "failed",
    AWAITING: "is waiting for your selection",
}
PATENT_CAVEAT = (
    "No legal opinion: this is a work summary for counsel review, and it says nothing about "
    "whether any invention is patentable."
)
KIND_WORDS = {
    "fact": "fact",
    "vendor_claim": "vendor claim",
    "inference": "inference",
    "unknown": "unknown",
    "conflict": "conflict",
}


def caveats(agent: str, findings: list[ReportFinding], status: str) -> list[str]:
    out: list[str] = []
    if agent == "patent":
        out.append(PATENT_CAVEAT)
    kinds = {f.kind for f in findings}
    if "vendor_claim" in kinds:
        out.append(
            "Vendor claims are stated by the vendors on their own pages. "
            "They were not checked independently."
        )
    if any("Reviewers raise" in f.text for f in findings):
        out.append(
            "Review themes come from a small sample. They show what some customers said; "
            "how common each theme is stays unknown."
        )
    unverified = sum(1 for f in findings if f.unverified)
    if unverified:
        out.append(
            "Findings with no excerpt behind them are shown as unverified or unknown "
            f"({unverified} here)."
        )
    if status not in ("done", AWAITING):
        out.append(f"The run {STATUS_WORDS.get(status, status)}, so some work may be missing.")
    return out


def _prices(findings: list[ReportFinding]) -> list[str]:
    seen: list[str] = []
    for f in findings:
        company = f.text.split(" price:")[0]
        if f.kind == "fact" and " price:" in f.text and company not in seen:
            seen.append(company)
    return seen


def research_follow_ups(findings: list[ReportFinding]) -> list[FollowUp]:
    out: list[FollowUp] = []
    for f in findings:
        if f.kind == "conflict":
            company = f.text.split(" shows ")[0]
            out.append(
                FollowUp(
                    label=f"Which {company} price is current?",
                    prompt=f"Research which of {company}'s two prices is current and where each "
                    "one comes from",
                )
            )
            break
    priced = _prices(findings)
    if len(priced) >= 2:
        out.append(
            FollowUp(
                label=f"Compare {priced[0]} and {priced[1]} pricing by room count",
                prompt=f"Research how {priced[0]} and {priced[1]} pricing compares by room count",
            )
        )
    for f in findings:
        if f.kind == "unknown" and "could not be verified" in f.text:
            company = f.text.split(":")[0]
            out.append(
                FollowUp(
                    label=f"Recheck {company}'s page",
                    prompt=f"Research {company} again and check its product page",
                )
            )
            break
    for f in findings:
        if f.text.startswith("Reviewers raise "):
            theme = f.text.removeprefix("Reviewers raise ").split(":")[0]
            out.append(
                FollowUp(
                    label=f"What do reviews say about {theme}?",
                    prompt=f"Research what customers say about {theme} across these competitors",
                )
            )
            break
    return out


def patent_follow_ups(findings: list[ReportFinding]) -> list[FollowUp]:
    out: list[FollowUp] = []
    for f in findings:
        head, _, rest = f.text.partition(": the suggested next step is ")
        if not rest:
            continue
        if rest.startswith(ACTIONS["more_evidence"]):
            out.append(
                FollowUp(
                    label=f"What evidence would move {head} to counsel review?",
                    prompt=f"For invention {head}, what evidence would move it to counsel review?",
                )
            )
        elif rest.startswith(ACTIONS["deprioritise"]):
            out.append(
                FollowUp(
                    label=f"What would change the call on {head}?",
                    prompt=f"For invention {head}, what would change the decision to "
                    "deprioritise it?",
                )
            )
        else:
            out.append(
                FollowUp(
                    label=f"What should counsel read first for {head}?",
                    prompt=f"For invention {head}, which prior-art publications should "
                    "counsel read first?",
                )
            )
    for f in findings:
        if f.kind == "conflict":
            pub = f.text.split(" has ")[0]
            out.append(
                FollowUp(
                    label=f"Resolve the status of {pub}",
                    prompt=f"For the patent review, how should the conflicting status of {pub} "
                    "be resolved?",
                )
            )
            break
    return out


def follow_ups(agent: str, findings: list[ReportFinding]) -> list[FollowUp]:
    found = patent_follow_ups(findings) if agent == "patent" else research_follow_ups(findings)
    return found[:MAX_FOLLOW_UPS]


def overview(agent: str, findings: list[ReportFinding], status: str) -> str:
    counts = Counter(f.kind for f in findings)
    parts = [f"{n} {KIND_WORDS[k]}{'s' if n != 1 else ''}" for k, n in counts.items()]
    words = STATUS_WORDS.get(status, status)
    first = (
        f"The {agent} run {words}. It recorded {len(findings)} findings: " + ", ".join(parts) + "."
        if findings
        else f"The {agent} run {words}. It recorded no findings."
    )
    gaps = sum(1 for f in findings if f.unverified)
    return f"{first} Unverified, with no excerpt behind them: {gaps}." if gaps else first


# Ids the model may mention are the findings' F-numbers and the sources' ids.
ID_LIKE = re.compile(r"\b(?:F\d+|src_[0-9a-f]+|exc_[0-9a-f]+|SYN-[A-Z]{2}-\d+)\b")
LEGAL_WORDS = re.compile(
    r"patentab|infring|freedom to operate|legal opinion|novel|obvious|inventive step|deadline"
    r"|grace period|file by|file before|\bclaims?\b|priority date",
    re.IGNORECASE,
)


# [F1], [F1, F2] or [src_x] in brackets, or a bare F-number or source id. A publication number
# such as SYN-US-1100001 is a name a person reads, so it stays unless it is in brackets.
_IDS = r"F\d+|src_[0-9a-f]+|exc_[0-9a-f]+|SYN-[A-Z]{2}-\d+"
_BRACKETED = re.compile(rf"[ \t]*\[\s*((?:{_IDS})(?:\s*,\s*(?:{_IDS}))*)\s*\]")
_BARE = re.compile(r"[ \t]*\b(F\d+|src_[0-9a-f]+|exc_[0-9a-f]+)\b")
_ID = re.compile(_IDS)
_LITERAL_MARK = re.compile(r"[ \t]*\[\d+\]")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_BARE_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_TAG = re.compile(r"</?[A-Za-z][^>]*>")


def plain(text: str) -> str:
    """The model's text without markdown images, links, bare URLs and HTML tags: the answer
    points to sources through the numbered markers and the Details card, never through links the
    model chose."""
    out = _TAG.sub("", _BARE_URL.sub("", _LINK.sub(r"\1", _IMAGE.sub("", text))))
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def numbered(text: str, findings: list[ReportFinding]) -> tuple[str, list[ReportCitation]]:
    """The overview with each finding or source id turned into a numbered marker [n], in order of
    first use. A source id points at the first finding that rests on it. Only ids of stored
    findings and sources reach here (the model's text is validated first), so every marker
    resolves; an id that does not is dropped rather than shown raw."""
    text = _LITERAL_MARK.sub("", text)  # only the code writes [n]; one the model typed is not ours
    owner: dict[str, str] = {}
    for f in findings:
        owner.setdefault(f.id, f.id)
        for s in f.sources:
            owner.setdefault(s.id, f.id)
    order: dict[str, int] = {}

    def swap(m: re.Match[str]) -> str:
        marks = ""
        for ident in _ID.findall(m.group(1)):
            finding = owner.get(ident)
            if finding is not None:
                n = order.setdefault(finding, len(order) + 1)
                marks += f"[{n}]"
        return f" {marks}" if marks else ""

    shown = _BARE.sub(swap, _BRACKETED.sub(swap, text))
    return shown.strip(), [ReportCitation(n=n, finding_id=f) for f, n in order.items()]
