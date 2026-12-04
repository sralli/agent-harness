"""The one label map: plain names and one-line details for what the chat and tracker show.

Everything here is a pure function of a kind, a content string or a tool call. Content that does
not parse, or a kind nobody mapped, falls back to a humanized kind and an empty detail; a label
never invents a value.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping

from pydantic import JsonValue

from harness.domain.types import Frozen, ToolOutcome

SUMMARY_MAX = 80
SECRET_KEY = re.compile(r"key|token|secret|password|auth|credential", re.IGNORECASE)
SECRET_PARAM = re.compile(
    r"([?&;][^=&\s]*(?:key|token|secret|password|auth|sig)[^=&\s]*=)[^&\s]*", re.IGNORECASE
)
SECRET_VALUE = re.compile(  # `sk-` keys and long runs that mix letters and digits (base64-like)
    r"sk-[A-Za-z0-9_-]{6,}|(?=[A-Za-z0-9+/]*\d)(?=[A-Za-z0-9+/]*[A-Za-z])[A-Za-z0-9+/]{32,}={0,2}"
)
REDACTED = "[hidden]"
BULKY_KEYS = frozenset({"content", "text", "body", "html", "document"})

KIND_NAMES: Mapping[str, str] = {
    "research-scope": "Research scope",
    "competitor-leads": "Competitor leads",
    "company-list": "Companies",
    "page-check": "Page checks",
    "voice-of-customer": "Customer voice",
    "typed-findings": "Typed findings",
    "competitor-matrix": "Competitor matrix",
    "experiment": "Proposed customer test",
    "partial-result-report": "Partial result report",
    "gap-questions": "Gap questions",
    "prior-art-families": "Prior-art families",
    "feature-matrix": "Claim chart",
    "recommendations": "Recommendations",
    "run-report": "Run report",
    "document": "Document",
    "selection": "Your selection",
    "field-validation": "Field checks",
    "counsel_packet": "Counsel packet",
    "handoff-request": "Handoff request",
    "form": "Form",
    "demo-note": "Demo note",
}
SKILL_PRESENT: Mapping[str, str] = {  # what the step is doing now, for the live trace header
    "scope-research": "Setting the research scope",
    "find-competitors": "Finding competitors",
    "resolve-companies": "Merging leads into companies",
    "check-pages": "Checking product pages",
    "voice-of-customer": "Reading customer voice",
    "type-findings": "Typing the findings",
    "build-competitor-matrix": "Building the competitor matrix",
    "propose-experiment": "Proposing a customer test",
    "invention-intake": "Reading the invention notes",
    "gap-questions": "Listing open questions",
    "prior-art-search": "Searching prior art",
    "feature-matrix": "Comparing features with prior art",
    "recommend-next-action": "Recommending next actions",
    "fill-disclosure-forms": "Filling the disclosure forms",
    "validate-fields": "Checking the form fields",
    "build-counsel-packet": "Building the counsel packet",
    "request-handoff": "Requesting the handoff",
    "legal-boundary-check": "Checking the legal boundary",
    "partial-result-report": "Writing a partial result report",
    "cite-excerpt": "Citing an excerpt",
    "merge-and-verify": "Merging and verifying results",
    "write-subagent-brief": "Writing a sub-agent brief",
    "explain-change": "Explaining the change",
}
FORM_NAMES: Mapping[str, str] = {
    "disclosure_form": "Disclosure form",
    "filing_worksheet": "Filing worksheet",
}
SKILL_LABELS: Mapping[str, str] = {
    "scope-research": "Set the research scope",
    "find-competitors": "Found competitors",
    "resolve-companies": "Merged leads into companies",
    "check-pages": "Checked product pages",
    "voice-of-customer": "Read customer voice",
    "type-findings": "Typed the findings",
    "build-competitor-matrix": "Built the competitor matrix",
    "propose-experiment": "Proposed a customer test",
    "invention-intake": "Read the invention notes",
    "gap-questions": "Listed open questions",
    "prior-art-search": "Searched prior art",
    "feature-matrix": "Compared features with prior art",
    "recommend-next-action": "Recommended next actions",
    "fill-disclosure-forms": "Filled the disclosure forms",
    "validate-fields": "Checked the form fields",
    "build-counsel-packet": "Built the counsel packet",
    "request-handoff": "Requested the handoff",
    "legal-boundary-check": "Checked the legal boundary",
    "partial-result-report": "Wrote a partial result report",
    "cite-excerpt": "Cited an excerpt",
    "merge-and-verify": "Merged and verified results",
    "write-subagent-brief": "Wrote a sub-agent brief",
    "explain-change": "Explained the change",
}


class FieldCounts(Frozen):
    complete: int
    missing: int
    needs_counsel: int

    @property
    def total(self) -> int:
        return self.complete + self.missing + self.needs_counsel


class ArtifactLabel(Frozen):
    name: str
    detail: str
    field_counts: FieldCounts | None = None


def humanize(text: str) -> str:
    """`some_kind-name` becomes `Some kind name`."""
    words = re.sub(r"[-_]+", " ", text).strip()
    return words[:1].upper() + words[1:]


def skill_label(skill: str | None) -> str | None:
    """A step's verb label from `name@version`; None when no skill ran."""
    if skill is None:
        return None
    name = skill.partition("@")[0]
    return SKILL_LABELS.get(name, humanize(name))


def skill_present(skill: str | None) -> str | None:
    """The same label in the present tense, for a step that is running; None when no skill ran."""
    if skill is None:
        return None
    name = skill.partition("@")[0]
    return SKILL_PRESENT.get(name) or skill_label(skill)


def call_outcome(outcome: ToolOutcome) -> str:
    """The four outcomes the chat shows: ok, denied, failed or limit."""
    if outcome in (ToolOutcome.OK, ToolOutcome.APPROVAL_REQUIRED):
        return "ok"
    if outcome is ToolOutcome.DENIED:
        return "denied"
    if outcome is ToolOutcome.BUDGET_EXHAUSTED:
        return "limit"
    return "failed"


def args_summary(args: Mapping[str, object]) -> str:
    """One line of a tool call's arguments: no secrets, no bulky text, at most 80 characters."""
    parts: list[str] = []
    for key, value in args.items():
        if SECRET_KEY.search(key) or key in BULKY_KEYS:
            continue
        if isinstance(value, str):
            parts.append(f"{key}={_one_line(value)}")
        elif isinstance(value, bool | int | float):
            parts.append(f"{key}={value}")
        elif isinstance(value, list):
            parts.append(f"{key}=[{len(value)}]")  # pyright: ignore[reportUnknownArgumentType]
    line = " ".join(parts)
    return line if len(line) <= SUMMARY_MAX else line[: SUMMARY_MAX - 3] + "..."


def _one_line(value: str) -> str:
    """A text value on one line, with token-like parts replaced: `sk-` keys, long base64-like
    runs, and the value of a query parameter named like a secret."""
    text = SECRET_PARAM.sub(rf"\1{REDACTED}", " ".join(value.split()))
    return SECRET_VALUE.sub(REDACTED, text)


def _json(content: str) -> JsonValue:
    try:
        return json.loads(content)
    except ValueError:
        return None


def _count(n: int, noun: str, plural: str = "") -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {plural or noun + 's'}"


def _statuses(fields: JsonValue) -> list[str]:
    if not isinstance(fields, dict):
        return []
    return [v for v in fields.values() if isinstance(v, str)]


def _counts(statuses: list[str]) -> FieldCounts:
    return FieldCounts(
        complete=statuses.count("complete"),
        missing=statuses.count("missing"),
        needs_counsel=statuses.count("needs_counsel"),
    )


def _count_line(counts: FieldCounts) -> str:
    return (
        f"{_count(counts.total, 'field')}: {counts.complete} complete, "
        f"{counts.missing} missing, {counts.needs_counsel} need counsel"
    )


def _subject(body: JsonValue, kind: str) -> str:
    """The invention a record covers, such as INV-1, or an empty string. Field checks cover
    several: their entries are keyed by invention."""
    if kind == "field-validation" and isinstance(body, dict):
        return ", ".join(sorted(body))
    if isinstance(body, dict):
        candidate = body.get("candidate")
        if isinstance(candidate, str):
            return candidate
        form = body.get("form")
        if isinstance(form, str) and ":" in form:
            return form.partition(":")[2]
    match = re.fullmatch(r"invention-record-(.+)", kind)
    return match.group(1).upper() if match else ""


def _list_size(body: JsonValue, key: str) -> int | None:
    value = body.get(key) if isinstance(body, dict) else body
    return len(value) if isinstance(value, list) else None


def _packet_counts(body: JsonValue) -> FieldCounts | None:
    forms = body.get("forms") if isinstance(body, dict) else None
    if not isinstance(forms, list):
        return None
    statuses: list[str] = []
    for form in forms:
        if isinstance(form, dict):
            statuses += _statuses(form.get("fields"))
    return _counts(statuses)


def _validation_counts(body: JsonValue) -> FieldCounts | None:
    if not isinstance(body, dict):
        return None
    statuses: list[str] = []
    for entry in body.values():
        if isinstance(entry, dict):
            statuses += _statuses(entry.get("fields"))
    return _counts(statuses)


def _detail(kind: str, body: JsonValue) -> tuple[str, FieldCounts | None]:
    if kind == "company-list" and isinstance(body, dict):
        n = _list_size(body, "companies")
        return (_count(n, "company", "companies") if n is not None else ""), None
    if kind == "competitor-matrix" and isinstance(body, dict):
        rows, cols = _list_size(body, "rows"), _list_size(body, "columns")
        if rows is not None and cols is not None:
            return f"{_count(rows, 'company', 'companies')} by {cols} features", None
    if kind == "competitor-leads":
        n = _list_size(body, "")
        return (_count(n, "lead") if n is not None else ""), None
    if kind == "page-check" and isinstance(body, list):
        ok = sum(1 for p in body if isinstance(p, dict) and p.get("status") == "verified")
        return f"{ok} verified, {len(body) - ok} unverified", None
    if kind == "recommendations":
        n = _list_size(body, "recommendations")
        return (_count(n, "recommendation") if n is not None else ""), None
    if kind == "document" and isinstance(body, dict):
        header = body.get("header")
        text = header.get("description") if isinstance(header, dict) else None
        return (text if isinstance(text, str) else ""), None
    if kind == "run-report":
        n = _list_size(body, "findings")
        return (_count(n, "finding") if n is not None else ""), None
    if kind == "selection" and isinstance(body, dict):
        picked = body.get("candidates")
        return (", ".join(str(c) for c in picked) if isinstance(picked, list) else ""), None
    if kind == "experiment" and isinstance(body, dict):
        note = body.get("thresholds_are")
        return (humanize(str(note)) if isinstance(note, str) else ""), None
    if kind == "counsel_packet":
        counts = _packet_counts(body)
        return (_count_line(counts) if counts else ""), counts
    if kind == "field-validation":
        counts = _validation_counts(body)
        return (_count_line(counts) if counts else ""), counts
    if kind == "form" and isinstance(body, dict):
        n = len(_statuses(body.get("fields")))
        return f"{_count(n, 'field')} filled", None
    if kind == "gap-questions":
        n = _list_size(body, "questions")
        return (_count(n, "open question") if n is not None else ""), None
    if kind == "prior-art-families":
        n = _list_size(body, "families")
        return (_count(n, "family", "families") if n is not None else ""), None
    return "", None


def _name(kind: str, body: JsonValue) -> str:
    subject = _subject(body, kind)
    if kind == "document" and isinstance(body, dict):
        header = body.get("header")
        title = header.get("title") if isinstance(header, dict) else None
        return title if isinstance(title, str) else "Document"
    if kind.startswith("invention-record-"):
        return f"Invention record · {subject}"
    if kind == "form" and isinstance(body, dict):
        template = str(body.get("form", "")).partition(":")[0]
        base = FORM_NAMES.get(template, humanize(template) if template else "Form")
        return f"{base} · {subject}" if subject else base
    base = KIND_NAMES.get(kind, humanize(kind))
    return f"{base} · {subject}" if subject else base


def artifact_label(kind: str, content: str) -> ArtifactLabel:
    """A person's name and one-line detail for one saved artifact."""
    body = _json(content)
    detail, counts = _detail(kind, body)
    return ArtifactLabel(name=_name(kind, body), detail=detail, field_counts=counts)
