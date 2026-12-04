"""The Competitor landscape report, written from the Research agent's saved outputs only."""

from __future__ import annotations

from dataclasses import dataclass

from harness.api.documents.md import (
    SourceList,
    cell,
    one_line,
    quote,
    table,
    upper_first,
    with_markers,
)
from harness.api.documents.models import LANDSCAPE, DocumentHeader
from harness.api.documents.narrative import Narrative
from harness.api.documents.records import Cell, Experiment, Matrix, Scope, VoiceDoc
from harness.api.report_records import PageCheck, RunRecords
from harness.api.report_research import ResearchFindings

NEEDED = ("typed-findings", "competitor-matrix", "page-check")
SOURCE_KINDS = (
    "research-scope",
    "company-list",
    "page-check",
    "voice-of-customer",
    "typed-findings",
    "competitor-matrix",
    "experiment",
)
CAVEATS = (
    "Prices come from vendor pages and are quoted as those pages state them, so they are not "
    "comparable across units, regions or dates. Customer themes rest on a small review sample "
    "and say nothing about how common they are."
)
EXCERPT_MAX = 240
NO_DATE = "Unknown (the page states no date)"
HEAD = [
    *["Company", "Product", "Region", "Price as the page states it", "Price date"],
    *["Vendor claim", "Page check", "Sources"],
]


@dataclass(frozen=True)
class Built:
    header: DocumentHeader
    markdown: str


def said(c: Cell) -> str:
    """One matrix cell in words: the value, or why there is none."""
    if c.state == "conflict":
        return "Conflict, see below"
    if c.state == "excerpt":
        return cell(c.value)
    if c.state == "unverified":
        return "Unverified, see Unknowns"  # the failure itself is written once, under Unknowns
    return f"Unknown ({cell(c.reason or 'no reason recorded')})"


def shorten(text: str) -> str:
    text = one_line(text)
    return text if len(text) <= EXCERPT_MAX else text[: EXCERPT_MAX - 1].rstrip() + "…"


class LandscapeBuilder:
    def __init__(self, records: RunRecords, narrative: Narrative | None) -> None:
        self._records = records
        self._narrative = narrative or Narrative()
        self._sources = SourceList()
        self._matrix = records.get("competitor-matrix", Matrix) or Matrix()
        self._checks = {c.name: c for c in records.get_list("page-check", PageCheck)}
        self._voice = records.get("voice-of-customer", VoiceDoc)
        self._urls = {s.source_id: s.url for s in self._matrix.sources if s.source_id}
        self._findings = ResearchFindings(records).build()

    def page(self, company: str, c: Cell) -> str:
        """The [n] marker of the page a cell was read from; empty when no page was read."""
        if c.source_id is None:
            return ""
        return self._sources.mark(c.source_id, f"{company} page", self._urls.get(c.source_id))

    def said_text(self, text: str | None, fallback: str) -> str:
        if not text:
            return fallback
        return with_markers(text, self._narrative.cites, self._sources) or fallback

    def summary(self) -> str:
        rows = self._matrix.rows
        verified = sum(
            1 for r in rows if (c := self._checks.get(r.company)) and c.status == "verified"
        )
        conflicts = sum(1 for r in rows if r.price.state == "conflict")
        scope = self._records.get("research-scope", Scope)
        where = f" ({cell(scope.geography.value)}; {cell(scope.segment.value)})" if scope else ""
        text = (
            f"{len(rows)} competitors were compared{where}. Their product pages were checked: "
            f"{verified} verified, {len(rows) - verified} could not be verified."
        )
        if conflicts:
            text += f" {conflicts} shows two different prices, kept side by side below."
        return text

    def meaning(self) -> str:
        """The rule-based reading of the findings."""
        gaps = sum(1 for r in self._matrix.rows if r.price.state in ("unknown", "unverified"))
        if gaps == 1:
            return "1 price is not known, so the table has a gap there."
        return f"{gaps} prices are not known, so the table has gaps there." if gaps > 1 else ""

    def competitors(self) -> list[str]:
        rows: list[list[str]] = []
        for r in self._matrix.rows:
            check = self._checks.get(r.company)
            cells = (r.product, r.region, r.price, *r.price.values, r.claim, r.sensing)
            marks = " ".join(dict.fromkeys(m for c in cells if (m := self.page(r.company, c))))
            date = NO_DATE if r.price.state == "excerpt" else "Not applicable"
            rows.append(
                [cell(r.company), said(r.product), said(r.region), said(r.price), date,
                 said(r.claim), cell(check.status if check else None), marks or "None"]
            )  # fmt: skip
        return ["## Competitors", "", *table(HEAD, rows)]

    def conflicts(self) -> list[str]:
        out = ["## Conflicts kept side by side", ""]
        found = [r for r in self._matrix.rows if r.price.state == "conflict"]
        if not found:
            return [*out, "No two sources disagreed.", ""]
        for r in found:
            out += [f"**{r.company}, price.** Two pages disagree. Neither is picked here.", ""]
            for v in r.price.values:
                text = v.excerpt or v.value or "Unknown"
                out += quote(text, f"{r.company} page {self.page(r.company, v)}")
        return out

    def complaints(self) -> list[str]:
        out = ["## What customers complain about", ""]
        voice = self._voice
        if voice is None or not voice.review_findings:
            return [*out, "No review themes were saved.", ""]
        if voice.review_count_unique is not None:
            total = voice.review_count_total
            collected = f" ({total} collected, duplicates removed)" if total is not None else ""
            out += [
                f"Sample: {voice.review_count_unique} unique reviews read{collected}. It shows "
                "what some customers said and gives no market-wide prevalence.",
                "",
            ]
        for t in voice.review_findings:
            note = f" {upper_first(one_line(t.note))}." if t.note else ""
            out += [
                f"### {upper_first(one_line(t.theme))}",
                "",
                f"{one_line(t.summary)}.{note}",
                "",
            ]
            for rv in t.reviews:
                rid = rv.get("review_id", "")
                who = f"Review {rid}, {rv.get('product', '')}, {rv.get('region', '')}"
                mark = self._sources.mark(rid, who, None, rv.get("date"))
                date = rv.get("date") or "date unknown"
                out += quote(shorten(rv.get("text", "")), f"{who}, {date} {mark}")
        return out

    def keywords(self) -> list[str]:
        out = ["## Search interest", ""]
        voice = self._voice
        if voice is None or not voice.keyword_findings:
            return [*out, "No keyword findings were saved.", ""]
        rows: list[list[str]] = []
        for k in voice.keyword_findings:
            m = k.monthly_searches
            if m is not None and m.kind == "known" and m.value is not None:
                volume = f"{m.value:g} {cell(k.unit)}"
            else:
                volume = f"Unknown ({cell(m.reason if m else None)})"
            title = f"Keyword data {k.keyword_id}: {k.keyword}, {k.geography}"
            mark = self._sources.mark(k.keyword_id or k.keyword, title, None, k.period or None)
            rows.append([cell(k.keyword), cell(k.geography), cell(k.period), volume, mark])
        note = f"Note: {one_line(voice.keyword_note)}." if voice.keyword_note else ""
        return [
            *out,
            *table(["Keyword", "Geography", "Period", "Volume", "Source"], rows),
            note,
            "",
        ]

    def disputed(self) -> list[str]:
        out = ["## Vendor claims a review disputes (inference)", ""]
        found = [
            f for f in self._findings if f.kind == "inference" and "points the other way" in f.text
        ]
        if not found:
            return []
        out += [
            "These are inferences from the findings above. Check them before relying on them.",
            "",
        ]
        for f in found:
            marks = " ".join(
                self._sources.mark(s.id, s.label, s.url, s.date) for s in f.sources if s.excerpt
            )
            out.append(f"- {f.text} {marks}".rstrip())
        return [*out, ""]

    def experiment(self) -> list[str]:
        out = ["## Proposed customer test", ""]
        exp = self._records.get("experiment", Experiment)
        if exp is None:
            return [*out, "No test was proposed.", ""]
        out += ["Everything here is a proposal; nothing was measured.", ""]
        rows = [
            ("Design", exp.design),
            ("Hypothesis", exp.hypothesis),
            ("What is measured", exp.measure),
            ("Counts as support", exp.support_if),
            ("Counts as evidence against", exp.against_if),
            ("Any other result", exp.otherwise),
        ]
        out += [f"- {name}: {one_line(text)}" for name, text in rows if text]
        for name, value in exp.thresholds.items():
            label = name.removeprefix("proposed_").replace("_", " ")
            out.append(f"- Threshold, {label}: {value} (a proposal)")
        return [*out, ""]

    def scope(self) -> list[str]:
        out = ["## Scope", ""]
        scope = self._records.get("research-scope", Scope)
        if scope is None:
            return [*out, "No research scope was saved.", ""]
        rows = [
            ("Segment", scope.segment),
            ("Geography", scope.geography),
            ("Research boundary", scope.boundary),
        ]
        shown = [(n, cell(c.value) if c.value else said(c)) for n, c in rows]
        return [*out, *[f"- {name}: {text}" for name, text in shown], ""]

    def unknowns(self) -> list[str]:
        out = ["## Unknowns", ""]
        found = [f.text for f in self._findings if f.kind == "unknown"]
        return [*out, *[f"- {t}" for t in found], *([] if found else ["- None recorded."]), ""]

    def build(self) -> Built:
        sections = [
            *self.competitors(), *self.conflicts(), *self.complaints(), *self.keywords(),
            *self.disputed(), *self.experiment(), *self.unknowns(),
        ]  # fmt: skip
        summary = self.said_text(self._narrative.summary, self.summary())
        reading = self.said_text(self._narrative.meaning, self.meaning())
        meaning = f"{reading} {CAVEATS}".strip()  # the caveats follow whatever words came first
        body = ["# Competitor landscape", "", "## Summary", "", summary, ""]
        body += [*self.scope(), "## What this means", "", meaning, "", *sections]
        refs = [r for k in SOURCE_KINDS if (r := self._records.ref(k))]
        named = [r for k in SOURCE_KINDS if (r := self._records.named_ref(k))]
        body += self._sources.render()
        body += ["## Built from", "", ", ".join(named), ""]
        header = DocumentHeader(
            title="Competitor landscape",
            agent="research",
            doc_kind=LANDSCAPE,
            subject=None,
            description=f"{len(self._matrix.rows)} competitors, conflicts, themes, sources",
            slug=LANDSCAPE,
            sources=refs,
        )
        return Built(header, "\n".join(body))
