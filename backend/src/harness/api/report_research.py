"""Research findings, built only from the run's saved artifacts and the excerpts in them."""

from __future__ import annotations

from harness.api.report_models import FindingKind, ReportFinding, ReportSource
from harness.api.report_records import (
    Excerpted,
    PageCheck,
    RunRecords,
    Theme,
    TypedFindings,
    Voice,
)

_PLAIN_FIELDS = frozenset({"product", "region"})  # shown in the competitor table already
_FIELD_WORDS = {"price": "price", "claim": "claim", "sensing": "sensing method"}


def _snippet(text: str, limit: int = 220) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class ResearchFindings:
    """One finding per fact, vendor claim, conflict, theme or gap, each with its excerpts."""

    def __init__(self, records: RunRecords) -> None:
        self._records = records
        self._findings: list[ReportFinding] = []
        self._typed = records.get("typed-findings", TypedFindings) or TypedFindings()
        self._voice = records.get("voice-of-customer", Voice)
        self._pages = records.get_list("page-check", PageCheck)
        self._urls = {p.source_id: p.url for c in self._pages for p in c.pages if p.source_id}
        self._by_excerpt = {f.excerpt_id: f for f in self._typed.findings if f.excerpt_id}
        self._reviews = {
            r.review_id: r
            for t in (self._voice.review_findings if self._voice else [])
            for r in t.reviews
        }

    def source(self, found: Excerpted, label: str) -> ReportSource:
        return ReportSource(
            id=found.source_id or found.excerpt_id or label,
            label=label,
            excerpt=found.excerpt,
            url=self._urls.get(found.source_id) if found.source_id else None,
            artifact=self._records.ref("typed-findings"),
        )

    def add(self, kind: FindingKind, text: str, sources: list[ReportSource]) -> None:
        self._findings.append(
            ReportFinding(id=f"F{len(self._findings) + 1}", text=text, kind=kind, sources=sources)
        )

    def conflicts(self) -> None:
        for c in self._typed.conflicts:
            values = [v.value or "Unknown" for v in c.values]
            word = _FIELD_WORDS.get(c.field, c.field)
            self.add(
                "conflict",
                f"{c.company} shows two different {word}s: " + " versus ".join(values) + ".",
                [self.source(v, f"{c.company} page, {v.value or 'Unknown'}") for v in c.values],
            )

    def typed(self) -> None:
        conflicted = {(c.company, c.field) for c in self._typed.conflicts}
        unverified: dict[str, list[Excerpted]] = {}
        for f in self._typed.findings:
            company = f.company or "A company"
            if f.kind == "unverified":
                unverified.setdefault(company, []).append(f)
            elif f.kind == "unknown":
                self.add(
                    "unknown",
                    f"{company}: {f.field} is unknown ({f.reason or 'no reason recorded'}).",
                    [],
                )
            elif f.kind == "inference":
                self.inference(f, company)
            elif f.field in _PLAIN_FIELDS or (company, f.field) in conflicted:
                continue
            elif f.kind in ("fact", "vendor_claim"):
                kind: FindingKind = "fact" if f.kind == "fact" else "vendor_claim"
                head = f"{company} {_FIELD_WORDS.get(f.field, f.field)}"
                self.add(
                    kind, f"{head}: {f.value or 'Unknown'}.", [self.source(f, f"{company} page")]
                )
        for company, items in unverified.items():
            fields = ", ".join(i.field for i in items)
            why = items[0].reason or "the page could not be checked"
            self.add("unknown", f"{company}: {fields} could not be verified ({why}).", [])

    def inference(self, f: Excerpted, company: str) -> None:
        sources = (
            [self.source(self._by_excerpt[f.against_excerpt_id], f"{company} page")]
            if (f.against_excerpt_id in self._by_excerpt)
            else []
        )
        for rid in f.review_ids:
            review = self._reviews.get(rid)
            if review is not None:
                sources.append(
                    self.review_source(review.review_id, review.text, review.product, review.date)
                )
        self.add(
            "inference",
            f"A customer review points the other way on {company}'s claim "
            f"({f.note or 'one review'}).",
            sources,
        )

    def review_source(self, rid: str, text: str, product: str, date: str | None) -> ReportSource:
        return ReportSource(
            id=rid,
            label=f"Review {rid}, {product}".strip(", "),
            excerpt=_snippet(text) or None,
            date=date,
            artifact=self._records.ref("voice-of-customer"),
        )

    def themes(self) -> None:
        for t in self._voice.review_findings if self._voice else []:
            self.theme(t)
        for k in self._voice.keyword_findings if self._voice else []:
            if k.monthly_searches is not None and k.monthly_searches.kind != "known":
                why = k.monthly_searches.reason or "not reported"
                self.add(
                    "unknown",
                    f'Search volume for "{k.keyword}" ({k.geography}) is unknown ({why}).',
                    [],
                )

    def theme(self, t: Theme) -> None:
        text = (
            f"Reviewers raise {t.theme}: {t.summary}. {t.note.capitalize()}."
            if t.note
            else f"Reviewers raise {t.theme}: {t.summary}."
        )
        sources = [self.review_source(r.review_id, r.text, r.product, r.date) for r in t.reviews]
        self.add("inference", text, sources)

    def build(self) -> list[ReportFinding]:
        self.conflicts()
        self.typed()
        self.themes()
        return self._findings
