"""Patent findings, built only from the run's saved artifacts. No view on patentability."""

from __future__ import annotations

import re

from harness.api.report_models import FindingKind, ReportFinding, ReportSource
from harness.api.report_records import (
    GapQuestions,
    InventionRecord,
    Member,
    PriorArt,
    Recommendations,
    RunRecords,
)

_AS_OF = re.compile(r"as of (\d{4}-\d{2}-\d{2})")
ACTIONS = {
    "counsel_review": "counsel review",
    "more_evidence": "more evidence first",
    "deprioritise": "deprioritise",
}


class PatentFindings:
    """Recommendations, closest prior art, status conflicts and missing details, with excerpts."""

    def __init__(self, records: RunRecords) -> None:
        self._records = records
        self._findings: list[ReportFinding] = []
        art = records.get("prior-art-families", PriorArt) or PriorArt()
        self._families = {f.family_id: f for f in art.families}
        self._members = {m.publication_id: m for f in art.families for m in f.members}
        self._notes = records.inventions()

    def add(self, kind: FindingKind, text: str, sources: list[ReportSource]) -> None:
        self._findings.append(
            ReportFinding(id=f"F{len(self._findings) + 1}", text=text, kind=kind, sources=sources)
        )

    def publication(self, member: Member) -> ReportSource:
        url = member.source_url if isinstance(member.source_url, str) else None
        claim = member.independent_claims[0] if member.independent_claims else None
        return ReportSource(
            id=member.publication_id,
            label=f"{member.publication_id}, first independent claim",
            excerpt=claim,
            url=url,
            date=member.publication_date,
            artifact=self._records.ref("prior-art-families"),
        )

    def note(self, ref: str, record: InventionRecord) -> ReportSource:
        return ReportSource(
            id=f"{record.source}@{record.note_version}",
            label=f"{record.invention_id} notes",
            excerpt=record.problem or None,
            date=record.note_date,
            artifact=ref,
        )

    def cite(self, cite: str) -> ReportSource:
        """The excerpt behind one cite; a cite nothing saved resolves to an id with no excerpt."""
        ident = cite.rpartition("@")[0] or cite
        member = self._members.get(ident)
        if member is not None:
            return self.publication(member)
        for ref, record in self._notes:
            if cite == f"{record.source}@{record.note_version}":
                return self.note(ref, record)
        return ReportSource(id=cite, label=cite, excerpt=None)

    def recommendations(self) -> None:
        recs = self._records.get("recommendations", Recommendations) or Recommendations()
        for r in recs.recommendations:
            close = (
                f" {r.features_close} of {r.features_total} features are close to "
                f"{r.closest_family}."
                if r.features_close is not None
                and r.features_total is not None
                and r.closest_family
                else ""
            )
            action = ACTIONS.get(r.action, r.action.replace("_", " "))
            self.add(
                "inference",
                f"{r.candidate}: the suggested next step is {action}.{close}",
                [self.cite(c) for c in r.cites],
            )
            family = self._families.get(r.closest_family or "")
            if family is not None and family.members:
                titles = family.members[0].title
                self.add(
                    "fact",
                    f"The closest prior-art family to {r.candidate} is "
                    f"{family.family_id} ({titles}).",
                    [self.publication(m) for m in family.members],
                )
        for pub in recs.unverified_publications:
            self.add(
                "unknown", f"Publication {pub} was not fetched, so its text was not reviewed.", []
            )

    def conflicts(self) -> None:
        for m in self._members.values():
            if not m.status_conflict:
                continue
            sources: list[ReportSource] = []
            for record in m.status_records:
                found = _AS_OF.search(record)
                url = m.source_url if isinstance(m.source_url, str) else None
                sources.append(
                    ReportSource(
                        id=m.publication_id,
                        label=f"{m.publication_id} status record",
                        excerpt=record,
                        url=url,
                        date=found.group(1) if found else None,
                        artifact=self._records.ref("prior-art-families"),
                    )
                )
            self.add(
                "conflict",
                f"{m.publication_id} has two status records that disagree: "
                + " versus ".join(m.status_records)
                + ".",
                sources,
            )

    def gaps(self) -> None:
        questions = self._records.get("gap-questions", GapQuestions) or GapQuestions()
        for q in questions.questions:
            ref = next((r for r, rec in self._notes if rec.invention_id == q.candidate), None)
            source = ReportSource(
                id=f"{q.candidate} notes",
                label=f"{q.candidate} notes",
                excerpt=q.source_line,
                artifact=ref,
            )
            self.add(
                "unknown",
                f"{q.candidate}: {q.field} is not written down. Ask {q.ask_of or 'the inventor'}.",
                [source],
            )

    def build(self) -> list[ReportFinding]:
        self.conflicts()
        self.recommendations()
        self.gaps()
        return self._findings
