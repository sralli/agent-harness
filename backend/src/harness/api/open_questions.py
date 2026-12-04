"""Which question a thread is waiting on, read from the step rows.

A question the person has not answered is a WAITING step with `next_action` `ask_user`; the loop
and the gap questions both write one. Reading it back gives the same card after a restart.
The card falls back to a free-text answer: the options of a model's `ask_user` are kept by the
process that asked, not in the row.
"""

from __future__ import annotations

from uuid import UUID

from harness.api.agui.seams import PendingInterrupt
from harness.api.chat_cards import question_card
from harness.domain.types import RunStatus, StepStatus
from harness.ports import RunStore, StepStore


class OpenQuestions:
    def __init__(self, runs: RunStore, steps: StepStore) -> None:
        self._runs = runs
        self._steps = steps

    async def find(self, user_id: UUID, thread_id: str) -> PendingInterrupt | None:
        """The newest unanswered question on the thread, or None."""
        runs = sorted(
            await self._runs.list_for_thread(user_id, thread_id), key=lambda r: r.created_at
        )
        for run in reversed(runs):
            if run.status is RunStatus.FAILED:  # a question of a run that died is not open
                continue
            waiting = [
                s
                for s in await self._steps.list_for_run(user_id, run.run_id)
                if s.status is StepStatus.WAITING and s.next_action == "ask_user" and s.blocker
            ]
            if waiting:
                step = waiting[-1]
                return question_card(run.run_id, f"ask-{step.step_id}", str(step.blocker), [])
        return None
