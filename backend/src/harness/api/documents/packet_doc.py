"""The Counsel packet as a readable document, one per selected invention.

Every value comes from the saved forms, the invention record and the prior-art records. A
complete packet is not filing approval, and the document says so.
"""

from __future__ import annotations

from harness.api.documents.landscape import Built
from harness.api.documents.md import (
    SourceList,
    as_recorded,
    cell,
    one_line,
    phrase,
    table,
    upper_first,
)
from harness.api.documents.memo import CLOSE, STATES, action_words, unwritten
from harness.api.documents.models import PACKET, DocumentHeader
from harness.api.documents.records import (
    AdviceDoc,
    FeatureMatrix,
    FormDoc,
    GapDoc,
    Invention,
    PacketDoc,
    PriorArtDoc,
)
from harness.api.report_records import RunRecords
from harness.domain.records import ArtifactRecord

APPROVAL = (
    "A complete packet is not filing approval. Counsel and the authorised client decide "
    "whether anything is filed, by whom and where."
)
STATUS_WORDS = {"complete": "Complete", "missing": "Missing", "needs_counsel": "Needs counsel"}
READINESS = {
    "draft": "Draft: a field is missing",
    "needs_counsel": "Needs counsel: every field is filled and counsel decides some of them",
    "ready": "Ready for counsel",
}
FIELD_NAMES = {
    "technical_explanation": "Technical explanation",
    "public_disclosure_history": "Public disclosure history",
    "coverage_questions_for_counsel": "Coverage questions for counsel",
    "prior_art_matrix": "Prior-art matrix",
    "source_references": "Source references",
    "unresolved_questions": "Unresolved questions",
    "figure_list": "Figure list",
    "applicant_entity": "Applicant entity",
    "earliest_public_disclosure": "Earliest public disclosure",
    "jurisdictions_to_consider": "Jurisdictions to consider",
    "ownership_notes": "Ownership notes",
}


def label(name: str) -> str:
    return FIELD_NAMES.get(name, upper_first(name.replace("_", " ")))


class PacketDocBuilder:
    def __init__(
        self,
        records: RunRecords,
        packet: ArtifactRecord,
        forms: dict[str, FormDoc],
        questions: list[tuple[str, str]],
    ) -> None:
        self._records = records
        self._packet_row = packet
        self._packet = PacketDoc.model_validate_json(packet.content)
        self._forms = forms  # form ref -> its saved values
        self._questions = questions  # (ref, text) of the counsel questions that name this invention
        self._sources = SourceList()
        self._name = self._packet.candidate
        self._inv = records.get(f"invention-record-{self._name.lower()}", Invention)
        self._advice = next(
            (r for r in (records.get("recommendations", AdviceDoc) or AdviceDoc()).recommendations
             if r.candidate == self._name),
            None,
        )  # fmt: skip
        art = records.get("prior-art-families", PriorArtDoc) or PriorArtDoc()
        self._families = {f.family_id: f for f in art.families}
        self._matrix = [
            r for r in (records.get("feature-matrix", FeatureMatrix) or FeatureMatrix()).rows
            if r.invention_id == self._name and not unwritten(r)
        ]  # fmt: skip
        self._gaps = [
            g for g in (records.get("gap-questions", GapDoc) or GapDoc()).questions
            if g.candidate == self._name
        ]  # fmt: skip

    def value(self, field: str) -> str | None:
        for entry in self._packet.forms:
            doc = self._forms.get(entry.ref)
            if doc is not None and field in doc.fields:
                return doc.fields[field]
        return None

    def form_tables(self) -> list[str]:
        out: list[str] = []
        for entry in self._packet.forms:
            doc = self._forms.get(entry.ref)
            kind = upper_first(entry.form.partition(":")[0].replace("_", " "))
            rows: list[list[str]] = []
            for name, status in entry.fields.items():
                value = doc.fields.get(name) if doc is not None else None
                shown = cell(value) if value is not None else "Missing: nothing is recorded"
                rows.append([label(name), shown, STATUS_WORDS.get(status, cell(status))])
            out += [f"### {kind}", "", f"Saved as {entry.ref}.", ""]
            out += table(["Field", "Value", "Status"], rows)
        return out

    def counts(self) -> str:
        statuses = [s for e in self._packet.forms for s in e.fields.values()]
        parts = [f"{statuses.count(k)} {STATUS_WORDS[k].lower()}" for k in STATUS_WORDS]
        return f"{len(statuses)} fields: " + ", ".join(parts)

    def explanation(self) -> list[str]:
        text = self.value("technical_explanation")
        mark = ""
        if self._inv is not None and self._inv.source:
            mark = self._sources.mark(
                f"{self._inv.source}@{self._inv.note_version}",
                f"{self._name} engineering note",
                None,
                self._inv.note_date,
            )
        shown = (
            one_line(text) + f" {mark}"
            if text
            else "Missing: the engineering note holds no technical explanation."
        )
        alt = self.value("alternatives")
        return [
            "## Technical explanation", "", shown, "",
            "## Alternatives", "", (one_line(alt) if alt else "Unknown: none recorded."), "",
        ]  # fmt: skip

    def contributors(self) -> list[str]:
        out = ["## Contributors and disclosure history", ""]
        inv = self._inv
        people = [
            f"{c.name} ({c.affiliation}, {c.kind})" for c in (inv.contributors if inv else [])
        ]
        out += [f"Contributors as recorded: {'; '.join(people) if people else 'Unknown'}.", ""]
        history = inv.disclosures if inv else []
        if not history:
            return [*out, "No public disclosure is recorded.", ""]
        rows = [
            [
                cell(d.disclosure_id),
                cell(d.date),
                cell(d.kind),
                cell(d.venue),
                cell(as_recorded(d.detail)),
            ]
            for d in history
        ]
        return [*out, *table(["Id", "Date", "Kind", "Venue", "Detail as recorded"], rows)]

    def figures(self) -> list[str]:
        text = self.value("figure_list") or "Unknown"
        return ["## Figures", "", one_line(text) + ".", ""]

    def prior_art(self) -> list[str]:
        out = ["## Prior-art comparison", ""]
        rec = self._advice
        family = self._families.get(rec.closest_family or "") if rec else None
        if rec is None or family is None:
            return [*out, "No prior-art comparison was saved for this invention.", ""]
        marks = " ".join(
            self._sources.mark(
                m.publication_id, f"{m.publication_id}, {m.title}", m.source_url, m.publication_date
            )
            for m in family.members
        )
        out += [
            f"Closest family: {family.family_id} {marks}. Advice: {action_words(rec.action)}.",
            "",
        ]
        rows: list[list[str]] = []
        for r in self._matrix:
            c = r.cells.get(family.family_id)
            if c is None:
                continue
            close = c.state == "disclosed" or (c.overlap is not None and c.overlap >= CLOSE)
            reading = "Overlaps" if close else STATES.get(c.state, cell(c.state))
            rows.append([cell(phrase(r.feature)), reading])
        return [*out, *table(["Feature", f"Against {family.family_id}"], rows)]

    def open_questions(self) -> list[str]:
        out = ["## Open questions for counsel", ""]
        items = [f"- {one_line(q)}" for _, q in self._questions]
        for entry in self._packet.forms:
            for name, status in entry.fields.items():
                if status in ("needs_counsel", "missing"):
                    word = "Confirm" if status == "needs_counsel" else "Supply, it is missing:"
                    items.append(f"- {word} {label(name).lower()}.")
        items += [
            f"- {upper_first(g.field)} is not written down. Ask {g.ask_of or 'the inventor'}."
            for g in self._gaps
        ]
        unresolved = self.value("unresolved_questions")
        if unresolved and not unresolved.startswith("none"):
            items.append(f"- Unresolved in the note: {one_line(unresolved)}.")
        return [*out, *(items or ["- None recorded."]), ""]

    def build(self) -> Built:
        readiness = READINESS.get(self._packet.readiness, cell(self._packet.readiness))
        version = self._packet_row.version
        head = [
            f"# Counsel packet {self._name}", "", f"> {APPROVAL}", "",
            f"Packet version {version}. Readiness: {readiness}. {self.counts()}.", "",
            "## Forms", "", *self.form_tables(),
        ]  # fmt: skip
        body = [
            *head, *self.explanation(), *self.contributors(), *self.figures(),
            *self.prior_art(), *self.open_questions(),
        ]  # fmt: skip
        body += self._sources.render()
        packet = f"{self._packet_row.artifact_id}@{version}"
        refs = [packet, *(e.ref for e in self._packet.forms)]
        named = [f"Counsel packet ({packet})", *(f"Form ({e.ref})" for e in self._packet.forms)]
        kind = f"invention-record-{self._name.lower()}"
        if (record := self._records.ref(kind)) and (said := self._records.named_ref(kind)):
            refs.append(record)
            named.append(said)
        refs += [ref for ref, _ in self._questions]
        named += [f"Counsel question ({ref})" for ref, _ in self._questions]
        body += ["## Built from", "", ", ".join(named), ""]
        title = self._inv.title if self._inv else ""
        header = DocumentHeader(
            title=f"Counsel packet {self._name}",
            agent="patent",
            doc_kind=PACKET,
            subject=self._name,
            description=f"{title}: {self.counts()}".strip(": "),
            slug=f"{PACKET}-{self._name}",
            sources=refs,
        )
        return Built(header, "\n".join(body))
