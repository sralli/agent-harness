"""The Invention review memo: one section per invention, from the Patent agent's saved outputs.

It is business prioritisation for counsel review. It states no view on patentability and does
not weigh anyone's right to use an invention; the caveat below says so in the document itself.
"""

from __future__ import annotations

from harness.api.documents.landscape import Built
from harness.api.documents.md import SourceList, cell, one_line, table, with_markers
from harness.api.documents.models import MEMO, DocumentHeader
from harness.api.documents.narrative import Narrative
from harness.api.documents.records import (
    Advice,
    AdviceDoc,
    FeatureMatrix,
    FeatureRow,
    GapDoc,
    Invention,
    PriorArtDoc,
    PriorFamily,
    Selection,
)
from harness.api.report_patent import ACTIONS
from harness.api.report_records import RunRecords
from harness.domain.labels import artifact_label

CAVEAT = (
    "This memo ranks inventions for a conversation with counsel. It is business prioritisation "
    "and gives no legal opinion: it says nothing about patentability, infringement or freedom "
    "to operate, drafts no claims, picks no deadline and files nothing. Counsel and the "
    "authorised client decide all of that."
)
NEEDED = ("recommendations", "prior-art-families", "feature-matrix")
SOURCE_KINDS = (
    "recommendations",
    "prior-art-families",
    "feature-matrix",
    "gap-questions",
    "selection",
)
CLOSE = 0.25  # the overlap the recommendation rules call close (skills/recommend-next-action)
STATES = {
    "disclosed": "disclosed in the text reviewed",
    "unclear": "unclear in the text reviewed",
    "not_found_in_text_reviewed": "not found in the text reviewed (not evidence of absence)",
    "unverified": "not checked: the publication was not fetched",
}
TO_WORDS = {
    "counsel_review": "for counsel review",
    "more_evidence": "for more evidence first",
    "deprioritise": "to deprioritise",
}


def action_words(action: str) -> str:
    return ACTIONS.get(action, action.replace("_", " "))


class MemoBuilder:
    def __init__(
        self,
        records: RunRecords,
        research: list[tuple[str, str]],
        narrative: Narrative | None,
    ) -> None:
        self._records = records
        self._research = research  # (id@version, plain name) of the Research outputs relied on
        self._narrative = narrative or Narrative()
        self._sources = SourceList()
        self._advice = records.get("recommendations", AdviceDoc) or AdviceDoc()
        art = records.get("prior-art-families", PriorArtDoc) or PriorArtDoc()
        self._families = {f.family_id: f for f in art.families}
        self._matrix = (records.get("feature-matrix", FeatureMatrix) or FeatureMatrix()).rows
        self._gaps = (records.get("gap-questions", GapDoc) or GapDoc()).questions

    def invention(self, name: str) -> Invention | None:
        return self._records.get(f"invention-record-{name.lower()}", Invention)

    def note_mark(self, rec: Invention) -> str:
        if not rec.source:
            return ""
        key = f"{rec.source}@{rec.note_version}"
        return self._sources.mark(key, f"{rec.invention_id} engineering note", None, rec.note_date)

    def family_marks(self, family: PriorFamily) -> str:
        return " ".join(
            self._sources.mark(
                m.publication_id, f"{m.publication_id}, {m.title}", m.source_url, m.publication_date
            )
            for m in family.members
        )

    def features(self, name: str, family: str | None) -> list[str]:
        rows: list[FeatureRow] = [r for r in self._matrix if r.invention_id == name]
        if not rows or family is None:
            return ["No feature comparison was saved for this invention.", ""]
        body: list[list[str]] = []
        for r in rows:
            c = r.cells.get(family)
            if c is None:
                body.append([cell(r.feature), "Not compared", "Unknown"])
                continue
            close = c.state == "disclosed" or (c.overlap is not None and c.overlap >= CLOSE)
            reading = "Overlaps" if close else STATES.get(c.state, cell(c.state))
            score = f"{c.overlap:.2f}" if c.overlap is not None else "Unknown"
            body.append([cell(r.feature), reading, score])
        scope = "abstract and independent claims"
        note = f"Text reviewed: {scope}. The score is a word overlap and carries no legal reading."
        return [*table(["Feature", f"Against {family}", "Word overlap"], body), note, ""]

    def section(self, rec: Advice) -> list[str]:
        name = rec.candidate
        inv = self.invention(name)
        title = f"{name} {inv.title}" if inv and inv.title else name
        out = [f"## {title}", ""]
        gain = [t.removeprefix("gain: ") for t in rec.tradeoffs if t.startswith("gain: ")]
        cost = [t.removeprefix("cost: ") for t in rec.tradeoffs if t.startswith("cost: ")]
        out += [f"**Next action: {action_words(rec.action)}.**", ""]
        if gain:
            out += [f"Why: {one_line(gain[0])}.", ""]
        family = self._families.get(rec.closest_family or "")
        if family is not None:
            marks = self.family_marks(family)
            close = ""
            if rec.features_close is not None and rec.features_total is not None:
                close = f" {rec.features_close} of {rec.features_total} features overlap with it."
            out += [
                f"**Closest prior-art family:** {family.family_id}.{close} {marks}".rstrip(),
                "",
            ]
            for m in family.members:
                status = cell(m.status_wording or None)
                flag = (
                    " Two status records disagree: " + "; ".join(m.status_records) + "."
                    if m.status_conflict
                    else ""
                )
                when = cell(m.publication_date)
                line = f"- {m.publication_id}, {cell(m.title)}, published {when}"
                out.append(f"{line}, status as stated: {status}.{flag}")
            out.append("")
        else:
            out += ["**Closest prior-art family:** Unknown.", ""]
        out += self.features(name, rec.closest_family)
        out += [
            "**Business importance:** not recorded in the saved outputs, so none is shown here.",
            "",
        ]
        if inv is not None:
            mark = self.note_mark(inv)
            out += [
                f"**Implementation evidence:** the engineering note {mark} (version "
                f"{inv.note_version}, dated {cell(inv.note_date)}) describes the mechanism. "
                "The saved outputs hold no test data.",
                "",
            ]
        asked = [g for g in self._gaps if g.candidate == name]
        risks = [f"- {one_line(c)}" for c in cost]
        risks += [
            f"- Not written down: {g.field} (ask {g.ask_of or 'the inventor'})." for g in asked
        ]
        if family is not None and any(m.status_conflict for m in family.members):
            risks.append(
                "- A publication in the closest family has two status records that disagree."
            )
        out += [
            "**Unresolved risks and missing information:**",
            "",
            *(risks or ["- None recorded."]),
            "",
        ]
        change = [f"- {one_line(w)}" for w in rec.would_change_if]
        out += [
            "**What new evidence would change the call:**",
            "",
            *(change or ["- None recorded."]),
            "",
        ]
        out += [self.research_lines(rec), ""]
        return out

    def research_lines(self, rec: Advice) -> str:
        used = [r for r in rec.research_refs]
        if not used:
            return (
                "**Research outputs used:** none were saved for this review. "
                "Reuse is not proof of novelty."
            )
        names = {ref: name for ref, name in self._research}
        listed = ", ".join(f"{names.get(r, 'Research output')} ({r})" for r in used)
        return f"**Research outputs used:** {listed}. Reuse is not proof of novelty."

    def selection(self) -> list[str]:
        chosen = self._records.get("selection", Selection)
        if chosen is None or not chosen.candidates:
            return ["Your selection: none saved yet.", ""]
        return [f"Your selection: {', '.join(chosen.candidates)}.", ""]

    def overview(self) -> list[str]:
        rows = [
            [
                cell(r.candidate),
                action_words(r.action).capitalize(),
                cell(r.closest_family),
                f"{r.features_close} of {r.features_total}"
                if r.features_close is not None and r.features_total is not None
                else "Unknown",
            ]
            for r in self._advice.recommendations
        ]
        return table(["Invention", "Next action", "Closest family", "Features overlapping"], rows)

    def default_summary(self) -> str:
        recs = self._advice.recommendations
        counts: dict[str, int] = {}
        for r in recs:
            counts[r.action] = counts.get(r.action, 0) + 1
        parts = ", ".join(f"{n} {TO_WORDS.get(a, action_words(a))}" for a, n in counts.items())
        return f"{len(recs)} inventions were reviewed: {parts}. Each section below says why."

    def build(self) -> Built:
        sections: list[str] = []
        for rec in self._advice.recommendations:
            sections += self.section(rec)
        summary = (
            with_markers(self._narrative.summary or "", self._narrative.cites, self._sources)
            or self.default_summary()
        )
        body = ["# Invention review memo", "", f"> {CAVEAT}", "", "## Summary", "", summary, ""]
        body += self.selection() + self.overview() + sections + self._sources.render()
        refs = [r for k in SOURCE_KINDS if (r := self._records.ref(k))]
        refs += [r for ref, _ in self._records.inventions() if (r := ref)]
        body += ["## Built from", "", ", ".join(refs), ""]
        header = DocumentHeader(
            title="Invention review memo",
            agent="patent",
            doc_kind=MEMO,
            subject=None,
            description=f"{len(self._advice.recommendations)} inventions, next actions, evidence",
            slug=MEMO,
            sources=refs,
        )
        return Built(header, "\n".join(body))


def research_names(rows: list[tuple[str, str, str]]) -> list[tuple[str, str]]:
    """(ref, plain name) for each Research output a recommendation relied on."""
    return [(ref, artifact_label(kind, content).name) for ref, kind, content in rows]
