"""The structured payloads around a change: `change.summary` after /changes, and the refs both
`change.summary` and `change.result` share. Everything is read from the asking user's records."""

from __future__ import annotations

import json
from uuid import UUID

from harness.core.changes.models import StaleWork
from harness.core.changes.tracker import QUESTIONS_KIND, SNAPSHOT_KINDS
from harness.domain.labels import artifact_label
from harness.domain.records import ArtifactRecord
from harness.domain.types import ArtifactStatus, VersionRef
from harness.ports import ApprovalStore, ArtifactStore


class CommandReply:
    """What a chat command answers: a short text and, when there is one, a CUSTOM event."""

    def __init__(
        self, text: str, event: str | None = None, value: dict[str, object] | None = None
    ) -> None:
        self.text = text
        self.event = event
        self.value = value


type Ref = dict[str, str | int]  # {id, version, kind, name}: the shape the UI reads
BOOKKEEPING = {
    QUESTIONS_KIND,
    "selection",
    *SNAPSHOT_KINDS,
}  # saved for the system, not worth showing as kept


def ref_of(row: ArtifactRecord) -> Ref:
    name = artifact_label(row.kind, row.content).name
    return {"id": row.artifact_id, "version": row.version, "kind": row.kind, "name": name}


async def counsel_questions(artifacts: ArtifactStore, user_id: UUID) -> list[str]:
    """Open questions for counsel, in the order they were saved."""
    rows = [
        r
        for r in await artifacts.list_for_user(user_id)
        if r.kind == QUESTIONS_KIND and r.status is ArtifactStatus.CURRENT
    ]
    return [str(json.loads(r.content)["question"]) for r in rows]


class ChangeSummary:
    def __init__(self, artifacts: ArtifactStore, approvals: ApprovalStore) -> None:
        self._artifacts = artifacts
        self._approvals = approvals

    async def build(
        self, user_id: UUID, changes: list[tuple[str, str]], work: StaleWork | None
    ) -> dict[str, object]:
        """The `change.summary` value. `work` is None when nothing of this user's depends on it."""
        marked = set(work.artifacts) if work else set[VersionRef]()
        rerun = await self._refs(user_id, work.artifacts if work else [])
        blocked = await self._refs(user_id, work.blocked if work else [])
        kept = [
            ref_of(r)
            for r in await self._artifacts.list_for_user(user_id)
            if r.status is ArtifactStatus.CURRENT
            and r.kind not in BOOKKEEPING
            and VersionRef(id=r.artifact_id, version=r.version) not in marked
            and await self._is_latest(user_id, r)
        ]
        cancelled: list[Ref] = []
        for approval_id in work.cancelled_approvals if work else []:
            record = await self._approvals.get(user_id, approval_id)
            packet = (
                await self._artifacts.get(user_id, record.packet_id, record.packet_version)
                if record is not None
                else None
            )
            if record is not None and packet is not None:
                named = artifact_label(packet.kind, packet.content).name
                cancelled.append(
                    {
                        "id": approval_id,
                        "version": record.packet_version,
                        "kind": "approval",
                        "name": f"Approval to send {named}",
                    }
                )
        return {
            "changes": [{"id": i, "title": t} for i, t in changes],
            "rerun": rerun,
            "blocked": blocked,
            "kept": kept,
            "approvals_cancelled": cancelled,
            "counsel_questions": await counsel_questions(self._artifacts, user_id) if work else [],
            "recheck_available": work is not None,
        }

    async def _refs(self, user_id: UUID, refs: list[VersionRef]) -> list[Ref]:
        out: list[Ref] = []
        for r in refs:
            row = await self._artifacts.get(user_id, r.id, r.version)
            if row is not None:
                out.append(ref_of(row))
        return out

    async def _is_latest(self, user_id: UUID, row: ArtifactRecord) -> bool:
        latest = await self._artifacts.get(user_id, row.artifact_id)
        return latest is not None and latest.version == row.version


def counsel_sentence(questions: list[str]) -> str:
    """`Counsel still has to answer: confirm P-5's contribution ...` from the stored questions."""
    asked = "; ".join(q.removeprefix("Counsel: ").rstrip(".") for q in questions)
    return f"Counsel still has to answer: {asked}."
