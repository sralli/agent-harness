"""The chat command that reruns the work a change made stale: `/recheck`.

A person starts it (decisions.md, D33). It reads the asking user's thread, finds the latest
versions that are stale, and reruns only those through the same skills and steps the Patent
handoff uses (`PatentHandoff`): the matrix and the advice when they are stale, then forms, field
checks and packets for the candidates whose packets are stale. A skill that makes the same content
again returns the same version, so unaffected work is not duplicated. A fresh approval is asked for
each ready packet; nothing is sent here.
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
from harness.domain.types import ArtifactStatus, EntityRef, RunStatus
from harness.ports import ArtifactStore, Clock, IdFactory, RunStore, StepStore

COMMAND = re.compile(r"^\s*(/recheck|recheck (the )?affected work)\b", re.IGNORECASE)
RESULT_EVENT = "change.result"
CHANGES_RUN_AGENT = "changes"  # the agent name on a run that only carries a command
PACKET, FORM, MATRIX, ADVICE = "counsel_packet", "form", "feature-matrix", "recommendations"
STEPS = (("matrix", "feature-matrix", MATRIX), ("advice", "recommend-next-action", ADVICE))
WORDS = {
    "counsel_review": "counsel review",
    "more_evidence": "more evidence first",
    "deprioritise": "lower priority",
}


class RecheckCommand:
    def __init__(
        self,
        handoff: PatentHandoff,
        runs: RunStore,
        artifacts: ArtifactStore,
        steps: StepStore,
        ids: IdFactory,
        clock: Clock,
    ) -> None:
        self._handoff = handoff
        self._runs, self._artifacts, self._steps = runs, artifacts, steps
        self._ids, self._clock = ids, clock

    @staticmethod
    def matches(message: str) -> bool:
        return COMMAND.match(message) is not None

    async def recheck(self, user_id: UUID, thread_id: str, run_id: str) -> CommandReply:
        """Rerun the stale work of this thread; say what changed and what still waits."""
        stale = await self._stale(user_id, thread_id)
        agent = AGENT if stale else CHANGES_RUN_AGENT
        await self._own_run(user_id, thread_id, run_id, agent)
        if not stale:
            return CommandReply(
                "Nothing in this thread is out of date, so there is nothing to rerun."
            )
        before = {r.kind: r for r in stale}
        tag = self._ids.new_id("rc") + "-"
        redo = {tag + name: skill for name, skill, kind in STEPS if kind in before}
        if redo:
            await self._handoff.redo(user_id, thread_id, run_id, redo)
        packets = [r for r in stale if r.kind in (PACKET, FORM)]
        affected = sorted({i.id for r in packets for i in r.inputs if isinstance(i, EntityRef)})
        asked: list[str] = []
        if affected:
            made = await self._handoff.prepare(
                user_id, thread_id, run_id, affected, affected, tag,
                await self._kept_forms(user_id, thread_id, affected),
            )  # fmt: skip
            asked = made.asked
        return await self._result(user_id, before.get(ADVICE), affected, asked)

    async def _stale(self, user_id: UUID, thread_id: str) -> list[ArtifactRecord]:
        """Latest versions in this thread's steps that are stale (a newer current one is not)."""
        found: dict[str, ArtifactRecord] = {}
        for run in await self._runs.list_for_thread(user_id, thread_id):
            for step in await self._steps.list_for_run(user_id, run.run_id):
                for ref in [*step.outputs, *step.input_versions]:
                    row = await self._artifacts.get(user_id, ref.id)
                    if row is not None and row.status is ArtifactStatus.STALE:
                        found[row.artifact_id] = row
        return list(found.values())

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

    async def _own_run(self, user_id: UUID, thread_id: str, run_id: str, agent: str) -> None:
        if await self._runs.get(user_id, run_id) is None:
            now = self._clock.now()
            await self._runs.put(
                RunRecord(run_id=run_id, thread_id=thread_id, user_id=user_id, agent=agent,
                          status=RunStatus.DONE, created_at=now, updated_at=now)
            )  # fmt: skip

    async def _result(
        self, user_id: UUID, old: ArtifactRecord | None, affected: list[str], asked: list[str]
    ) -> CommandReply:
        moved = await self._moves(user_id, old)
        questions = await counsel_questions(self._artifacts, user_id)
        packets = [r for r in await self._artifacts.list_for_user(user_id) if r.kind == PACKET]
        latest: dict[str, ArtifactRecord] = {}
        for r in packets:
            if r.artifact_id not in latest or r.version > latest[r.artifact_id].version:
                latest[r.artifact_id] = r
        waiting = [
            r
            for r in latest.values()
            if any(i.id in affected for i in r.inputs if isinstance(i, EntityRef))
            and (r.status is not ArtifactStatus.CURRENT or self._owes(r, questions, asked))
        ]
        still: list[Ref] = [ref_of(r) for r in waiting]
        parts = moved or ["The advice for each invention is unchanged by the new evidence."]
        if asked:
            parts.append(f"Rebuilt the packet for {', '.join(asked)}; a fresh approval is waiting.")
        elif affected:
            parts.append(f"Rebuilt the work for {', '.join(affected)}; no send was requested.")
        if still and questions:
            parts.append(counsel_sentence(questions))
        value: dict[str, object] = {
            "summary": " ".join(parts),
            "shortlist_changed": bool(moved),
            "still_blocked": still,
        }
        return CommandReply(" ".join(parts), RESULT_EVENT, value)

    @staticmethod
    def _owes(packet: ArtifactRecord, questions: list[str], asked: list[str]) -> bool:
        """A rebuilt packet still waits on a person: an open counsel question names its
        invention, or no send could be requested for it."""
        invention = next((i.id for i in packet.inputs if isinstance(i, EntityRef)), "")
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
