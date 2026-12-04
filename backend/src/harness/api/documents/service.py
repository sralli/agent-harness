"""Builds, versions and files the documents of a thread from its saved artifacts.

`sync` is safe to call after any run or recheck: a document whose content and sources did not
change keeps its version, one whose sources changed gets a new version, and one whose sources are
still stale is left alone until they are rebuilt. Documents carry their sources as inputs, so a
change marks them stale like any other output.
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from harness.api.documents.files import OutputWriter
from harness.api.documents.landscape import NEEDED as LANDSCAPE_NEEDED
from harness.api.documents.landscape import Built, LandscapeBuilder
from harness.api.documents.memo import NEEDED as MEMO_NEEDED
from harness.api.documents.memo import MemoBuilder, PacketLink, research_names
from harness.api.documents.models import (
    KIND,
    DocumentBody,
    DocumentCard,
    filename,
)
from harness.api.documents.narrative import Narrative
from harness.api.documents.packet_doc import PacketDocBuilder
from harness.api.documents.records import AdviceDoc, CounselQuestion, FormDoc, Selection
from harness.api.legal_boundary import LegalBoundary
from harness.api.report_records import RunRecords
from harness.core.evidence.versioning import ArtifactVersioner
from harness.domain.keys import stable_hash
from harness.domain.records import ArtifactRecord
from harness.domain.types import ArtifactStatus, EntityRef, VersionRef
from harness.ports import ArtifactStore, Clock, RunStore, StepStore

PACKET_KIND = "counsel_packet"
QUESTIONS = "counsel-questions"


def document_id(user_id: UUID, thread_id: str, slug: str) -> str:
    return "doc_" + stable_hash([str(user_id), thread_id, slug])[:16]


def ref_of(row: ArtifactRecord) -> str:
    return f"{row.artifact_id}@{row.version}"


class DocumentService:
    def __init__(
        self,
        artifacts: ArtifactStore,
        runs: RunStore,
        steps: StepStore,
        clock: Clock,
        writer: OutputWriter,
        boundary: LegalBoundary,
    ) -> None:
        self._boundary = boundary
        self._artifacts = artifacts
        self._runs = runs
        self._steps = steps
        self._writer = writer
        self._versioner = ArtifactVersioner(artifacts, clock)

    async def thread_rows(self, user_id: UUID, thread_id: str) -> list[ArtifactRecord]:
        """The newest saved version of each artifact this thread's steps made or read."""
        ids: dict[str, None] = {}
        for run in await self._runs.list_for_thread(user_id, thread_id):
            for step in await self._steps.list_for_run(user_id, run.run_id):
                for ref in [*step.outputs, *step.input_versions]:
                    ids[ref.id] = None
        found = [await self._artifacts.get(user_id, i) for i in ids]
        return [r for r in found if r is not None and r.kind != KIND]

    async def sync(
        self,
        user_id: UUID,
        thread_id: str,
        narratives: Mapping[str, Narrative] | None = None,
        agent: str | None = None,
        only_changed: bool = False,
        stale_only: bool = False,
    ) -> list[DocumentCard]:
        """Build every document this thread's records allow; the cards of those now current.

        `agent` limits the work to that agent's documents; `only_changed` returns only the
        documents that got a new version (what a recheck reports); `stale_only` rebuilds only a
        document whose latest version is stale, so a recheck leaves every other one as it is."""
        said = narratives or {}
        rows = await self.thread_rows(user_id, thread_id)
        latest = {
            r.kind: r for r in rows if r.kind != PACKET_KIND and r.status is ArtifactStatus.CURRENT
        }
        records = RunRecords({k: v for k, v in latest.items()})
        cards: list[DocumentCard] = []
        if agent in (None, "research") and all(k in latest for k in LANDSCAPE_NEEDED):
            built = LandscapeBuilder(records, said.get("research")).build()
            cards.append(await self.save(user_id, thread_id, built, [], stale_only))
        if agent in (None, "patent"):
            cards += await self.patent(
                user_id, thread_id, rows, latest, records, said.get("patent"), stale_only
            )
        return [c for c in cards if c.changed or not only_changed]

    async def patent(
        self,
        user_id: UUID,
        thread_id: str,
        rows: list[ArtifactRecord],
        latest: dict[str, ArtifactRecord],
        records: RunRecords,
        narrative: Narrative | None,
        stale_only: bool,
    ) -> list[DocumentCard]:
        cards: list[DocumentCard] = []
        inventions = [rec.invention_id for _, rec in records.inventions()]
        chosen = records.get("selection", Selection) or Selection()
        questions = await self.counsel_questions(user_id, set(chosen.candidates))
        packets: dict[str, DocumentCard] = {}
        for packet in (r for r in rows if r.kind == PACKET_KIND):
            if packet.status is not ArtifactStatus.CURRENT:
                continue
            card = await self.packet_card(
                user_id, thread_id, packet, records, questions, stale_only
            )
            if card is not None and card.subject is not None:
                packets[card.subject] = card
        entities: list[VersionRef | EntityRef] = [EntityRef(id=i) for i in inventions]
        if all(k in latest for k in MEMO_NEEDED) and inventions:
            advice = records.get("recommendations", AdviceDoc) or AdviceDoc()
            names = await self.research_outputs(user_id, advice)
            links = {
                k: PacketLink(c.artifact_id, c.version, c.filename) for k, c in packets.items()
            }
            built = MemoBuilder(records, names, narrative, links).build()
            cards.append(await self.save(user_id, thread_id, built, entities, stale_only))
        return [*cards, *packets.values()]

    async def packet_card(
        self,
        user_id: UUID,
        thread_id: str,
        packet: ArtifactRecord,
        records: RunRecords,
        questions: list[tuple[str, CounselQuestion]],
        stale_only: bool,
    ) -> DocumentCard | None:
        who = next((i.id for i in packet.inputs if isinstance(i, EntityRef)), "")
        forms: dict[str, FormDoc] = {}
        for ref in (i for i in packet.inputs if isinstance(i, VersionRef)):
            row = await self._artifacts.get(user_id, ref.id, ref.version)
            if row is None or row.status is not ArtifactStatus.CURRENT:
                return None
            forms[str(ref)] = FormDoc.model_validate_json(row.content)
        asked = [(ref, q.question) for ref, q in questions if q.subject == who]
        built = PacketDocBuilder(records, packet, forms, asked).build()
        return await self.save(user_id, thread_id, built, [EntityRef(id=who)], stale_only)

    async def research_outputs(self, user_id: UUID, advice: AdviceDoc) -> list[tuple[str, str]]:
        found: list[tuple[str, str, str]] = []
        for ref in dict.fromkeys(r for a in advice.recommendations for r in a.research_refs):
            ident, _, version = ref.rpartition("@")
            row = (
                await self._artifacts.get(user_id, ident, int(version))
                if version.isdigit()
                else None
            )
            if row is not None:
                found.append((ref, row.kind, row.content))
        return research_names(found)

    async def counsel_questions(
        self, user_id: UUID, selected: set[str]
    ) -> list[tuple[str, CounselQuestion]]:
        """The current counsel questions about the inventions this thread selected, by ref."""
        found: list[tuple[str, CounselQuestion]] = []
        for row in await self._artifacts.list_for_user(user_id):
            if row.kind != QUESTIONS or row.status is not ArtifactStatus.CURRENT:
                continue
            question = CounselQuestion.model_validate_json(row.content)
            if question.subject in selected:
                found.append((ref_of(row), question))
        return found

    async def save(
        self,
        user_id: UUID,
        thread_id: str,
        built: Built,
        extra: list[VersionRef | EntityRef],
        stale_only: bool = False,
    ) -> DocumentCard:
        built = Built(built.header, self._boundary.clean_markdown(built.markdown))
        inputs: list[VersionRef | EntityRef] = []
        for ref in built.header.sources:
            ident, _, version = ref.rpartition("@")
            inputs.append(VersionRef(id=ident, version=int(version)))
        inputs += extra
        body = DocumentBody(header=built.header, markdown=built.markdown)
        content = body.model_dump_json()
        ident = document_id(user_id, thread_id, built.header.slug)
        before = await self._artifacts.get(user_id, ident)
        if stale_only and before is not None and before.status is ArtifactStatus.CURRENT:
            return self.card(before, built, False)  # not stale: a recheck leaves it as it is
        row = await self._versioner.save(user_id, ident, KIND, content, inputs)
        changed = before is None or before.version != row.version
        self._writer.write(user_id, ident, filename(built.header.slug, row.version), built.markdown)
        return self.card(row, built, changed)

    @staticmethod
    def card(row: ArtifactRecord, built: Built, changed: bool) -> DocumentCard:
        header = built.header
        return DocumentCard(
            artifact_id=row.artifact_id,
            version=row.version,
            title=header.title,
            description=header.description,
            doc_kind=header.doc_kind,
            subject=header.subject,
            agent=header.agent,
            status=row.status.value,
            filename=filename(header.slug, row.version),
            changed=changed,
        )
