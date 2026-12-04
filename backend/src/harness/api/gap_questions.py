"""The gap questions of the candidates a person selected, asked in the chat and answered once.

`gap-questions` (saved at intake) lists what a note leaves out. Nothing is asked about a
candidate nobody selected; once one is selected, each open question is asked the same way as a
loop question: a WAITING step row holds it, so it survives a restart. The person's answers are
saved as the `gap-answers` artifact, and a question with an answer is not asked again.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from harness.api.agui.seams import PendingInterrupt
from harness.api.approval_flow import BadAnswer
from harness.api.chat_cards import question_card
from harness.api.patent_handoff import AGENT, PatentHandoff
from harness.domain.records import StepRecord
from harness.domain.types import StepStatus
from harness.ports import ArtifactStore, Clock, StepStore

type Json = dict[str, Any]  # Any: artifact JSON


class GapQuestions:
    def __init__(
        self, handoff: PatentHandoff, artifacts: ArtifactStore, steps: StepStore, clock: Clock
    ) -> None:
        self._handoff = handoff
        self._artifacts = artifacts
        self._steps = steps
        self._clock = clock

    async def selected(self, user_id: UUID) -> list[str]:
        """The candidates in the person's latest saved selection."""
        saved = await self._latest(user_id, "selection")
        return [str(c) for c in saved.get("selected", [])]

    async def open(self, user_id: UUID, chosen: list[str]) -> list[Json]:
        """Questions about the chosen candidates that have no answer yet, in the note's order."""
        asked = (await self._latest(user_id, "gap-questions")).get("questions", [])
        given = (await self._latest(user_id, "gap-answers")).get("answers", [])
        done = {(a["candidate"], a["field"]) for a in given}
        return [
            q
            for q in asked
            if q["candidate"] in chosen and (q["candidate"], q["field"]) not in done
        ]

    async def ask(
        self, user_id: UUID, thread_id: str, run_id: str, chosen: list[str]
    ) -> PendingInterrupt | None:
        """The card for the first open question, or None when nothing is left to ask."""
        todo = await self.open(user_id, chosen)
        if not todo:
            return None
        gap = todo[0]
        step_id = f"{run_id}-gap-{gap['candidate']}-{gap['field']}".replace(" ", "-")
        if not await self._steps.history(user_id, step_id):
            await self._steps.append(
                StepRecord(
                    step_id=step_id, run_id=run_id, thread_id=thread_id, user_id=user_id,
                    agent=AGENT, phase="select", status=StepStatus.WAITING,
                    blocker=gap["question"], next_action="ask_user",
                    started_at=self._clock.now(),
                )
            )  # fmt: skip
        return question_card(run_id, f"ask-{step_id}", str(gap["question"]), [])

    async def answer(
        self, user_id: UUID, thread_id: str, pending: PendingInterrupt, text: str
    ) -> None:
        """Save the answer to the open question this card stands for and close its step."""
        step_id = pending.interrupt_id.removeprefix("ask-")
        todo = await self.open(user_id, await self.selected(user_id))
        gap = next(
            (
                q for q in todo
                if f"{pending.run_id}-gap-{q['candidate']}-{q['field']}".replace(" ", "-") == step_id
            ),
            None,
        )  # fmt: skip
        if gap is None:  # the selection changed, or the question was answered elsewhere
            raise BadAnswer("that question is no longer open")
        await self._handoff.save_gap_answer(
            user_id, thread_id, pending.run_id,
            {"candidate": gap["candidate"], "field": gap["field"], "question": gap["question"],
             "answer": text, "answered_by": "the person in the chat"},
        )  # fmt: skip
        last = (await self._steps.history(user_id, step_id))[-1]
        await self._steps.append(
            last.model_copy(
                update={
                    "status": StepStatus.DONE, "blocker": None, "next_action": "decide",
                    "finished_at": self._clock.now(), "seq": None,
                }
            )
        )  # fmt: skip

    async def _latest(self, user_id: UUID, kind: str) -> Json:
        rows = [r for r in await self._artifacts.list_for_user(user_id) if r.kind == kind]
        if not rows:
            return {}
        content: Json = json.loads(max(rows, key=lambda r: r.version).content)
        return content
