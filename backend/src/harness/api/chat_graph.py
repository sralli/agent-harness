"""The root graph behind POST /agui: routes a request to the parent loop or to the open card.

Which card is open is read from the stores (approvals, step rows), so it is the same after a
restart. A question's options are the one thing kept here, per thread: they are not in the row.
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
    TextStream,
)
from harness.api.approval_flow import ApprovalFlow, BadAnswer
from harness.api.capabilities import Capabilities
from harness.api.change_command import ChangeCommand
from harness.api.change_summary import CommandReply
from harness.api.chat_cards import question_card
from harness.api.chat_tables import competitor_table, recommendation_table
from harness.api.documents.service import DocumentService
from harness.api.gap_questions import GapQuestions
from harness.api.open_questions import OpenQuestions
from harness.api.patent_handoff import AGENT, SELECT_GATE, PatentHandoff
from harness.api.readiness_command import ReadinessCommand
from harness.api.recheck_command import RecheckCommand
from harness.api.report_text import AWAITING
from harness.api.run_report import RunReport
from harness.core.loop import LoopResult, Outcome, ParentLoop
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
        questions: OpenQuestions,
        gaps: GapQuestions,
        readiness: ReadinessCommand,
        reports: RunReport,
        capabilities: Capabilities,
        documents: DocumentService,
    ) -> None:
        self._documents = documents
        self._reports = reports
        self._capabilities = capabilities
        self._readiness = readiness
        self._open = questions
        self._gaps = gaps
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
            or await self._question(user_id, thread_id)
            or await self._handoff.pending_selection(user_id, thread_id)
        )

    async def _question(self, user_id: UUID, thread_id: str) -> PendingInterrupt | None:
        """The open question from the step rows, with the options this process remembers."""
        stored = await self._open.find(user_id, thread_id)
        kept = self._questions.get((user_id, thread_id))
        if stored is not None and kept is not None and kept.interrupt_id == stored.interrupt_id:
            return kept
        return stored

    async def start(
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        message: str,
        history: list[dict[str, str]] | None = None,
    ) -> AsyncIterator[GraphSignal]:
        if self._changes.matches(message):
            for signal in self._reply(await self._changes.apply(user_id, thread_id, run_id)):
                yield signal
            return
        if self._rechecks.matches(message):
            async for signal in self._recheck(user_id, thread_id, run_id):
                yield signal
            return
        if self._readiness.matches(message):  # not a request for work: say why it stays as it is
            await self._changes.own_run(user_id, thread_id, run_id)  # the page loads history for it
            for signal in self._reply(await self._readiness.reply(user_id, message)):
                yield signal
            return
        result = await self._loop.start(user_id, thread_id, run_id, message, history)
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
        asking = pending.interrupt_id.startswith("ask-")  # the text is that question's answer
        if isinstance(answer, str) and not asking and self._readiness.matches(answer):
            for signal in self._reply(await self._readiness.reply(user_id, answer)):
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
            if isinstance(answer, str):  # typed text never picks a candidate
                raise BadAnswer("choose a candidate on the card above")
            form = _form(answer)
            chosen = list(dict.fromkeys(str(form[k]) for k in ("first", "second") if form.get(k)))
            await self._handoff.record_selection(user_id, thread_id, pending.run_id, chosen)
            async for signal in self._after_selection(user_id, thread_id, pending.run_id, chosen):
                yield signal
        else:
            open_now = await self._question(user_id, thread_id)
            if open_now is None or open_now.interrupt_id != pending.interrupt_id:
                raise BadAnswer("that question is no longer open")
            text = str(_form(answer).get("answer", "")).strip()
            if not text:
                raise BadAnswer("an answer is required")
            if pending.interrupt_id.startswith(f"ask-{pending.run_id}-gap-"):
                await self._gaps.answer(user_id, thread_id, pending, text)
                chosen = await self._gaps.selected(user_id)
                async for signal in self._after_selection(
                    user_id, thread_id, pending.run_id, chosen
                ):
                    yield signal
                return
            result = await self._loop.resume(user_id, pending.run_id, text)
            self._questions.pop((user_id, thread_id), None)  # only once the loop took the answer
            async for signal in self._after_loop(user_id, thread_id, pending.run_id, result):
                yield signal

    async def _after_selection(
        self, user_id: UUID, thread_id: str, run_id: str, chosen: list[str]
    ) -> AsyncIterator[GraphSignal]:
        """Ask what the notes of the chosen candidates leave out, one question at a time; when
        nothing is left to ask, build the forms and packets and show the approvals."""
        card = await self._gaps.ask(user_id, thread_id, run_id, chosen)
        if card is not None:
            yield self._say(
                f"Selected {', '.join(chosen)}. A detail is missing from a note, and the forms "
                "should not guess it. One question first."
            )
            yield AskInterrupt(interrupt=card)
            return
        made = await self._handoff.prepare(user_id, thread_id, run_id, chosen, chosen)
        built = made.built if made.built is not None else chosen
        done = (
            "Forms, field checks and packets are built."
            if built == sorted(chosen)
            else f"Forms, field checks and packets are built for {', '.join(built) or 'none'}."
        )
        yield self._say(f"Selected {', '.join(chosen)}. {done} " + "; ".join(made.notes))
        for signal in await self._document_signals(user_id, thread_id, "patent"):
            yield signal
        async for signal in self._next(user_id, thread_id):
            yield signal

    async def _recheck(
        self, user_id: UUID, thread_id: str, run_id: str
    ) -> AsyncIterator[GraphSignal]:
        """Rerun the stale work, then show whatever now waits for a person (a fresh approval)."""
        text, *result = self._reply(await self._rechecks.recheck(user_id, thread_id, run_id))
        yield text
        # the rebuilt documents come before the result, which stays the last card of the run
        for signal in await self._document_signals(user_id, thread_id, None, only_changed=True):
            yield signal
        for signal in result:
            yield signal
        still = await self.pending_interrupt(user_id, thread_id)
        if still is not None:
            yield AskInterrupt(interrupt=still)

    async def _document_signals(
        self, user_id: UUID, thread_id: str, agent: str | None, only_changed: bool = False
    ) -> list[GraphSignal]:
        """`document.ready` for the documents the thread's records now allow."""
        cards = await self._documents.sync(
            user_id, thread_id, None, agent, only_changed, stale_only=only_changed
        )
        return [CustomSignal(name="document.ready", value=c.model_dump(mode="json")) for c in cards]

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
        if result.status == Outcome.CLARIFY.value:  # the router's question is the whole reply
            yield self._say(result.reason)
            yield CustomSignal(name="capabilities", value=self._capabilities.value())
            return
        if result.status == "paused" and result.question is not None:
            stored = await self._open.find(user_id, thread_id)
            card = question_card(
                run_id,
                stored.interrupt_id if stored else self._ids.new_id("int"),
                result.question,
                result.options,
            )
            self._questions[(user_id, thread_id)] = card
            yield AskInterrupt(interrupt=card)
            return
        if result.agent == AGENT and result.gate == SELECT_GATE:
            card = await self._handoff.pending_selection(user_id, thread_id)
            if card is not None:
                table = await recommendation_table(self._artifacts, user_id, result.refs)
                if table is not None:
                    yield CustomSignal(name="table.recommendations", value=table)
                for signal in await self._report(user_id, thread_id, run_id, result, AWAITING):
                    yield signal
                yield AskInterrupt(interrupt=card)
                return
        if result.agent == "research":
            table = await competitor_table(self._artifacts, user_id, result.refs)
            if table is not None:
                yield CustomSignal(name="table.competitors", value=table)
        who = result.agent.capitalize() if result.agent else "The run"
        verb = ENDED.get(result.status, f"ended {result.status}")
        report = await self._report(user_id, thread_id, run_id, result)
        if report:
            if result.status != Outcome.DONE.value:  # one plain line above the answer
                head = result.reason.strip().splitlines()[0][:160] if result.reason.strip() else ""
                yield self._say(f"{who} {verb}{f' ({head})' if head else ''}.")
            for signal in report:  # the details first, so every [n] has its target, then the words
                yield signal
            return
        head = result.reason.strip().splitlines()[0][:160] if result.reason.strip() else ""
        n = len(result.refs)
        saved = f"{n} output{'' if n == 1 else 's'} saved."
        note = f" ({head})" if head else ""
        yield self._say(f"{who} {verb}{note}. {saved}")

    async def _report(
        self, user_id: UUID, thread_id: str, run_id: str, result: LoopResult, status: str = ""
    ) -> list[GraphSignal]:
        signals = await self._reports.signals(
            user_id,
            thread_id,
            run_id,
            result.agent,
            status or result.status,
            result.refs,
            result.request,
        )
        ready = next((s for s in signals if s.name == "report.ready"), None)
        if ready is None:
            return [*signals]
        answer = TextStream(message_id=self._ids.new_id("msg"), text=str(ready.value["overview"]))
        return [*signals, answer]  # report.ready first: Stop in the middle of the words keeps it

    def _say(self, text: str) -> TextReply:
        return TextReply(message_id=self._ids.new_id("msg"), text=text.strip())
