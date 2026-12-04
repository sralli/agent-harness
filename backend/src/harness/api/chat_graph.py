"""The root graph behind POST /agui: routes a request to the parent loop or to the open card.

Which card is open is read from the stores (approvals, step rows); only a loop question, which
lives in the loop's checkpoint, is remembered here per thread.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

from pydantic import JsonValue

from harness.api.agui.seams import (
    AskInterrupt,
    CustomSignal,
    GraphSignal,
    PendingInterrupt,
    TextReply,
)
from harness.api.approval_flow import ApprovalFlow, BadAnswer
from harness.api.change_command import ChangeCommand
from harness.api.change_summary import CommandReply
from harness.api.chat_cards import question_card
from harness.api.chat_tables import competitor_table, recommendation_table
from harness.api.patent_handoff import AGENT, SELECT_GATE, PatentHandoff
from harness.api.recheck_command import RecheckCommand
from harness.core.loop import LoopResult, ParentLoop
from harness.ports import ArtifactStore, IdFactory, RunStore

type Answer = dict[str, object]
ENDED = {
    "done": "finished",
    "partial": "stopped with a partial result",
    "blocked": "is blocked",
    "failed": "failed",
}


def _form(answer: JsonValue) -> Answer:
    """The structured answer a card sends, or the plain text typed into the chat."""
    if isinstance(answer, str):
        return {"answer": answer}
    if isinstance(answer, dict):
        inner = answer.get("answer")
        return (
            dict(inner)
            if answer.get("kind") == "answer" and isinstance(inner, dict)
            else dict(answer)
        )
    raise BadAnswer("the answer must be text or a form")


class ChatGraph:
    def __init__(
        self,
        loop: ParentLoop,
        handoff: PatentHandoff,
        approvals: ApprovalFlow,
        artifacts: ArtifactStore,
        runs: RunStore,
        ids: IdFactory,
        changes: ChangeCommand,
        rechecks: RecheckCommand,
    ) -> None:
        self._changes = changes
        self._rechecks = rechecks
        self._loop = loop
        self._handoff = handoff
        self._approvals = approvals
        self._artifacts = artifacts
        self._runs = runs
        self._ids = ids
        self._questions: dict[tuple[UUID, str], PendingInterrupt] = {}

    async def pending_interrupt(self, user_id: UUID, thread_id: str) -> PendingInterrupt | None:
        return (
            await self._approvals.pending(user_id, thread_id)
            or await self._handoff.pending_selection(user_id, thread_id)
            or self._questions.get((user_id, thread_id))
        )

    async def start(
        self, user_id: UUID, thread_id: str, run_id: str, message: str
    ) -> AsyncIterator[GraphSignal]:
        if self._changes.matches(message):
            for signal in self._reply(await self._changes.apply(user_id, thread_id, run_id)):
                yield signal
            return
        if self._rechecks.matches(message):
            async for signal in self._recheck(user_id, thread_id, run_id):
                yield signal
            return
        result = await self._loop.start(user_id, thread_id, run_id, message)
        async for signal in self._after_loop(user_id, thread_id, run_id, result):
            yield signal

    async def resume(
        self, user_id: UUID, pending: PendingInterrupt, answer: JsonValue
    ) -> AsyncIterator[GraphSignal]:
        thread_id = await self._thread_of(user_id, pending)
        if isinstance(answer, str) and self._changes.matches(answer):
            # The command does not answer the open card; the card is shown again unless the
            # change cancelled it.
            for signal in self._reply(
                await self._changes.apply(user_id, thread_id, pending.run_id)
            ):
                yield signal
            still = await self.pending_interrupt(user_id, thread_id)
            if still is not None:
                yield AskInterrupt(interrupt=still)
            return
        if isinstance(answer, str) and self._rechecks.matches(answer):
            async for signal in self._recheck(user_id, thread_id, pending.run_id):
                yield signal
            return
        if pending.reason == "approval":
            async for signal in self._approvals.decide(user_id, pending, answer):
                yield signal
            async for signal in self._next(user_id, thread_id):
                yield signal
        elif pending.interrupt_id.startswith("select-"):
            form = _form(answer)
            chosen = list(dict.fromkeys(str(form[k]) for k in ("first", "second") if form.get(k)))
            made = await self._handoff.select(user_id, thread_id, pending.run_id, chosen)
            yield self._say(
                f"Selected {', '.join(chosen)}. Forms, field checks and packets are built. "
                + "; ".join(made.notes)
            )
            async for signal in self._next(user_id, thread_id):
                yield signal
        else:
            if self._questions.get((user_id, thread_id)) != pending:
                raise BadAnswer("that question is no longer open")
            text = str(_form(answer).get("answer", "")).strip()
            if not text:
                raise BadAnswer("an answer is required")
            result = await self._loop.resume(user_id, pending.run_id, text)
            self._questions.pop((user_id, thread_id), None)  # only once the loop took the answer
            async for signal in self._after_loop(user_id, thread_id, pending.run_id, result):
                yield signal

    async def _recheck(
        self, user_id: UUID, thread_id: str, run_id: str
    ) -> AsyncIterator[GraphSignal]:
        """Rerun the stale work, then show whatever now waits for a person (a fresh approval)."""
        for signal in self._reply(await self._rechecks.recheck(user_id, thread_id, run_id)):
            yield signal
        still = await self.pending_interrupt(user_id, thread_id)
        if still is not None:
            yield AskInterrupt(interrupt=still)

    def _reply(self, reply: CommandReply) -> list[GraphSignal]:
        events: list[GraphSignal] = []
        if reply.event is not None and reply.value is not None:
            events.append(CustomSignal(name=reply.event, value=reply.value))
        return [self._say(reply.text), *events]

    async def _thread_of(self, user_id: UUID, pending: PendingInterrupt) -> str:
        run = await self._runs.get(user_id, pending.run_id)
        if run is None:
            raise BadAnswer("that question is no longer open")
        return run.thread_id

    async def _next(self, user_id: UUID, thread_id: str) -> AsyncIterator[GraphSignal]:
        after = await self._approvals.pending(user_id, thread_id)
        if after is not None:
            yield AskInterrupt(interrupt=after)
        else:
            yield self._say("Nothing more is waiting for approval.")

    async def _after_loop(
        self, user_id: UUID, thread_id: str, run_id: str, result: LoopResult
    ) -> AsyncIterator[GraphSignal]:
        if result.status == "paused" and result.question is not None:
            card = question_card(run_id, self._ids.new_id("int"), result.question, result.options)
            self._questions[(user_id, thread_id)] = card
            yield AskInterrupt(interrupt=card)
            return
        if result.agent == AGENT and result.gate == SELECT_GATE:
            card = await self._handoff.pending_selection(user_id, thread_id)
            if card is not None:
                table = await recommendation_table(self._artifacts, user_id, result.refs)
                if table is not None:
                    yield CustomSignal(name="table.recommendations", value=table)
                yield AskInterrupt(interrupt=card)
                return
        if result.agent == "research":
            table = await competitor_table(self._artifacts, user_id, result.refs)
            if table is not None:
                yield CustomSignal(name="table.competitors", value=table)
        head = result.reason.strip().splitlines()[0][:160] if result.reason.strip() else ""
        n = len(result.refs)
        saved = f"{n} output{'' if n == 1 else 's'} saved."
        who = result.agent.capitalize() if result.agent else "The run"
        verb = ENDED.get(result.status, f"ended {result.status}")
        note = f" ({head})" if head else ""
        yield self._say(f"{who} {verb}{note}. {saved}")

    def _say(self, text: str) -> TextReply:
        return TextReply(message_id=self._ids.new_id("msg"), text=text.strip())
