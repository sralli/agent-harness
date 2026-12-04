"""The chat command that reruns the work a change made stale: `/recheck`.

A person starts it (decisions.md, D33). It reads the asking user's thread, finds the latest
versions that are stale, and reruns only those through the same skills and steps the Patent
handoff uses (`PatentHandoff`): the matrix and the advice when they are stale, then forms, field
checks and packets for the candidates whose packets are stale. A skill that makes the same content
again returns the same version, so unaffected work is not duplicated. A fresh approval is asked for
a rebuilt packet only when the new advice for that invention is counsel review and no open counsel
question names it (D33 addendum); nothing is sent here.

The run is written RUNNING first and DONE at the end, and "work to do" also counts a current
packet that was never asked about, so a crash part-way leaves work the next `/recheck` finishes.
"""

from __future__ import annotations

import json
import re
from uuid import UUID

from harness.api.change_summary import (
    CommandReply,
    Ref,
    counsel_questions,
    counsel_sentence,
    ref_of,
)
from harness.api.patent_handoff import AGENT, PatentHandoff
from harness.domain.records import ArtifactRecord, RunRecord
from harness.domain.types import ArtifactStatus, EntityRef, Readiness, RunStatus, VersionRef
from harness.ports import ApprovalStore, ArtifactStore, Clock, IdFactory, RunStore, StepStore

COMMAND = re.compile(r"^\s*(/recheck|recheck (the )?affected work)\b", re.IGNORECASE)
RESULT_EVENT = "change.result"
CHANGES_RUN_AGENT = "changes"  # the agent name on a run that only carries a command
PACKET, FORM, MATRIX, ADVICE = "counsel_packet", "form", "feature-matrix", "recommendations"
HANDLED = {MATRIX, ADVICE, FORM, PACKET, "field-validation"}  # kinds a recheck rebuilds
STEPS = (("matrix", "feature-matrix", MATRIX), ("advice", "recommend-next-action", ADVICE))
COUNSEL = "counsel_review"
WORDS = {
    "counsel_review": "counsel review",
    "more_evidence": "more evidence first",
    "deprioritise": "lower priority",
}


def send_warranted(action: str, invention: str, questions: list[str]) -> str | None:
    """None when a send may be requested for `invention`; else the plain reason it may not.

    A send is warranted when the advice is counsel review and no open counsel question names the
    invention (D33 addendum)."""
    if action != COUNSEL:
        return f"the advice for it is now {WORDS.get(action, action)}"
    if any(invention in q for q in questions):
        return "counsel has an open question about it"
    return None


def invention_of(row: ArtifactRecord) -> str:
    return next((i.id for i in row.inputs if isinstance(i, EntityRef)), "")


class RecheckCommand:
    def __init__(
        self,
        handoff: PatentHandoff,
        runs: RunStore,
        artifacts: ArtifactStore,
        steps: StepStore,
        approvals: ApprovalStore,
        ids: IdFactory,
        clock: Clock,
    ) -> None:
        self._handoff = handoff
        self._runs, self._artifacts, self._steps = runs, artifacts, steps
        self._approvals = approvals
        self._ids, self._clock = ids, clock

    @staticmethod
    def matches(message: str) -> bool:
        return COMMAND.match(message) is not None

    async def recheck(self, user_id: UUID, thread_id: str, run_id: str) -> CommandReply:
        """Rerun the stale work of this thread; say what changed and what still waits."""
        stale = await self._stale(user_id, thread_id)
        if not stale and not await self._unsent(user_id, thread_id, set()):
            await self._own_run(user_id, thread_id, run_id, CHANGES_RUN_AGENT, RunStatus.DONE)
            return CommandReply(
                "Nothing in this thread is out of date, so there is nothing to rerun."
            )
        own = await self._own_run(user_id, thread_id, run_id, AGENT, RunStatus.RUNNING)
        try:
            reply = await self._work(user_id, thread_id, run_id, stale)
        except BaseException:
            if own:
                await self._runs.set_status(user_id, run_id, RunStatus.FAILED, self._clock.now())
            raise
        if own:
            await self._runs.set_status(user_id, run_id, RunStatus.DONE, self._clock.now())
        return reply

    async def _work(
        self, user_id: UUID, thread_id: str, run_id: str, stale: list[ArtifactRecord]
    ) -> CommandReply:
        kinds = {r.kind for r in stale}
        old_advice = await self._pre_change_advice(user_id)
        tag = self._ids.new_id("rc") + "-"
        redo = {tag + name: skill for name, skill, kind in STEPS if kind in kinds}
        if redo:
            await self._handoff.redo(user_id, thread_id, run_id, redo)
        affected = sorted({invention_of(r) for r in stale if r.kind in (PACKET, FORM)} - {""})
        advice = await self._advice_by_invention(user_id)
        questions = await counsel_questions(self._artifacts, user_id)
        skipped = {
            i: why for i in affected if (why := self._why_not(advice, i, questions)) is not None
        }
        asked: list[str] = []
        notes: list[str] = []
        if affected:
            made = await self._handoff.prepare(
                user_id, thread_id, run_id, affected,
                [i for i in affected if i not in skipped], tag,
                await self._kept_forms(user_id, thread_id, affected),
                save_selection=False,
            )  # fmt: skip
            asked, notes = made.asked, made.notes
        # a crash after the rebuild but before the ask leaves current packets nobody was asked about
        owed = await self._unsent(user_id, thread_id, set(affected))
        if owed:
            again = await self._handoff.ask(
                user_id, thread_id, run_id, tag, owed, [str(p["candidate"]) for p in owed]
            )
            asked, notes = [*asked, *again.asked], [*notes, *again.notes]
        scope = [*affected, *(str(p["candidate"]) for p in owed)]
        notes = [f"No send requested for {i}: {why}." for i, why in skipped.items()] + notes
        undone = [r for r in stale if r.kind not in HANDLED]
        return await self._result(user_id, old_advice, scope, asked, notes, undone)

    @staticmethod
    def _why_not(advice: dict[str, str], invention: str, questions: list[str]) -> str | None:
        action = advice.get(invention)
        return None if action is None else send_warranted(action, invention, questions)

    async def _advice_by_invention(self, user_id: UUID) -> dict[str, str]:
        latest = await self._latest(user_id, ADVICE)
        if latest is None:
            return {}
        return {r["candidate"]: r["action"] for r in json.loads(latest.content)["recommendations"]}

    async def _latest(self, user_id: UUID, kind: str) -> ArtifactRecord | None:
        rows = [r for r in await self._artifacts.list_for_user(user_id) if r.kind == kind]
        return max(rows, key=lambda r: r.version, default=None)

    async def _pre_change_advice(self, user_id: UUID) -> ArtifactRecord | None:
        """The advice as it stood before the change: the newest version marked stale. Reading it
        here (not from this run) keeps the comparison right when an earlier try already redid it."""
        rows = [
            r
            for r in await self._artifacts.list_for_user(user_id)
            if r.kind == ADVICE and r.status is ArtifactStatus.STALE
        ]
        return max(rows, key=lambda r: r.version, default=None)

    async def _stale(self, user_id: UUID, thread_id: str) -> list[ArtifactRecord]:
        """Latest versions in this thread's steps that are stale (a newer current one is not)."""
        found: dict[str, ArtifactRecord] = {}
        for ref in await self._thread_refs(user_id, thread_id):
            row = await self._artifacts.get(user_id, ref.id)
            if row is not None and row.status is ArtifactStatus.STALE:
                found[row.artifact_id] = row
        return list(found.values())

    async def _thread_refs(self, user_id: UUID, thread_id: str) -> list[VersionRef]:
        refs: list[VersionRef] = []
        for run in await self._runs.list_for_thread(user_id, thread_id):
            for step in await self._steps.list_for_run(user_id, run.run_id):
                refs += [*step.outputs, *step.input_versions]
        return refs

    async def _packets(self, user_id: UUID, thread_id: str) -> list[ArtifactRecord]:
        """The newest version of each packet this thread built."""
        latest: dict[str, ArtifactRecord] = {}
        for ref in await self._thread_refs(user_id, thread_id):
            row = await self._artifacts.get(user_id, ref.id)
            if row is not None and row.kind == PACKET:
                latest[row.artifact_id] = row
        return list(latest.values())

    async def _unsent(
        self, user_id: UUID, thread_id: str, skip: set[str]
    ) -> list[dict[str, str | int]]:
        """Current packets that may be built but have no approval of any kind, where the advice
        and the counsel questions allow a send: work a crashed recheck left undone."""
        advice = await self._advice_by_invention(user_id)
        questions = await counsel_questions(self._artifacts, user_id)
        out: list[dict[str, str | int]] = []
        for row in await self._packets(user_id, thread_id):
            who = invention_of(row)
            readiness = json.loads(row.content)["readiness"]
            if (
                row.status is not ArtifactStatus.CURRENT
                or who in skip
                or readiness == Readiness.DRAFT.value
                or who not in advice
                or send_warranted(advice[who], who, questions) is not None
                or await self._approvals.list_for_packet(user_id, row.artifact_id, row.version)
            ):
                continue
            out.append(
                {"candidate": who, "packet_id": row.artifact_id, "version": row.version,
                 "readiness": readiness}
            )  # fmt: skip
        return out

    async def _kept_forms(
        self, user_id: UUID, thread_id: str, affected: list[str]
    ) -> dict[str, list[str]]:
        """Form ids of the candidates this thread filled that the change did not touch."""
        kept: dict[str, list[str]] = {}
        for run in await self._runs.list_for_thread(user_id, thread_id):
            for step in await self._steps.list_for_run(user_id, run.run_id):
                for ref in step.outputs:
                    row = await self._artifacts.get(user_id, ref.id)
                    if row is None or row.kind != FORM:
                        continue
                    for i in row.inputs:
                        if isinstance(i, EntityRef) and i.id not in affected:
                            kept.setdefault(i.id, [])
                            if row.artifact_id not in kept[i.id]:
                                kept[i.id].append(row.artifact_id)
        return kept

    async def _own_run(
        self, user_id: UUID, thread_id: str, run_id: str, agent: str, status: RunStatus
    ) -> bool:
        """The run row this command writes; False when the run already exists (a card answered
        in an older run), which is then left as it is."""
        if await self._runs.get(user_id, run_id) is not None:
            return False
        now = self._clock.now()
        await self._runs.put(
            RunRecord(run_id=run_id, thread_id=thread_id, user_id=user_id, agent=agent,
                      status=status, created_at=now, updated_at=now)
        )  # fmt: skip
        return True

    async def _result(
        self,
        user_id: UUID,
        old: ArtifactRecord | None,
        scope: list[str],
        asked: list[str],
        notes: list[str],
        undone: list[ArtifactRecord],
    ) -> CommandReply:
        moved = await self._moves(user_id, old)
        questions = await counsel_questions(self._artifacts, user_id)
        latest = {r.artifact_id: r for r in await self._all_packets(user_id)}
        waiting = [
            r
            for r in latest.values()
            if invention_of(r) in scope
            and (r.status is not ArtifactStatus.CURRENT or self._owes(r, questions, asked))
        ]
        still: list[Ref] = [ref_of(r) for r in [*waiting, *undone]]
        parts = moved or ["The advice for each invention is unchanged by the new evidence."]
        if asked:
            parts.append(f"Rebuilt the packet for {', '.join(asked)}; a fresh approval is waiting.")
        parts += notes
        if waiting and questions:
            parts.append(counsel_sentence(questions))
        if undone:
            names = ", ".join(str(ref_of(r)["name"]) for r in undone)
            parts.append(f"Not rechecked by the app: {names}.")
        value: dict[str, object] = {
            "summary": " ".join(parts),
            "shortlist_changed": bool(moved),
            "still_blocked": still,
        }
        return CommandReply(" ".join(parts), RESULT_EVENT, value)

    async def _all_packets(self, user_id: UUID) -> list[ArtifactRecord]:
        rows = [r for r in await self._artifacts.list_for_user(user_id) if r.kind == PACKET]
        return sorted(rows, key=lambda r: r.version)

    @staticmethod
    def _owes(packet: ArtifactRecord, questions: list[str], asked: list[str]) -> bool:
        """A rebuilt packet still waits on a person: an open counsel question names its
        invention, or no send was requested for it."""
        invention = invention_of(packet)
        return any(invention in q for q in questions) or invention not in asked

    async def _moves(self, user_id: UUID, old: ArtifactRecord | None) -> list[str]:
        """Which inventions the advice now treats differently, in plain words."""
        if old is None:
            return []
        new = await self._artifacts.get(user_id, old.artifact_id)
        if new is None or new.version == old.version:
            return []
        was = {r["candidate"]: r for r in json.loads(old.content)["recommendations"]}
        out: list[str] = []
        for rec in json.loads(new.content)["recommendations"]:
            prior = was.get(rec["candidate"])
            if prior is None or prior["action"] == rec["action"]:
                continue
            out.append(
                f"{rec['candidate']} moved from {WORDS[prior['action']]} to "
                f"{WORDS[rec['action']]}: {rec['features_close']} of {rec['features_total']} "
                f"features now overlap with {rec['closest_family']}."
            )
        return out
