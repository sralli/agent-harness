"""One AG-UI request: verify owner, resume a pending interrupt or start a run, stream events."""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

from ag_ui.core import (
    BaseEvent,
    Interrupt,
    RunAgentInput,
    RunErrorEvent,
    RunFinishedEvent,
    RunFinishedInterruptOutcome,
    RunFinishedSuccessOutcome,
    RunStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
)
from ag_ui.core import CustomEvent as AgCustom
from pydantic import JsonValue

from harness.api.agui import mapping
from harness.api.agui.buffer import RunEventBuffer
from harness.api.agui.seams import (
    AskInterrupt,
    CustomSignal,
    GraphSignal,
    PendingInterrupt,
    RootGraph,
    TextReply,
    ThreadOwnership,
)
from harness.domain.errors import HarnessError, NotFound
from harness.domain.records import StepRecord
from harness.ports import IdFactory, StepStore


def _last_user_text(request: RunAgentInput) -> str:
    for message in reversed(request.messages):
        if message.role == "user" and isinstance(message.content, str):
            return message.content
    return ""


def _answer(request: RunAgentInput, pending: PendingInterrupt) -> JsonValue | None:
    """The person's answer, or None when the request carries none (a reload reconnecting)."""
    for entry in request.resume or []:
        if entry.interrupt_id == pending.interrupt_id and entry.payload is not None:
            return entry.payload
    text = _last_user_text(request).strip()
    return text or None


class AguiService:
    def __init__(
        self,
        graph: RootGraph,
        steps: StepStore,
        owners: ThreadOwnership,
        buffer: RunEventBuffer,
        ids: IdFactory,
    ) -> None:
        self._graph = graph
        self._steps = steps
        self._owners = owners
        self._buffer = buffer
        self._ids = ids

    async def authorize(self, user_id: UUID, thread_id: str) -> None:
        if not await self._owners.claim(user_id, thread_id):
            # Same error as a missing thread: another user's thread must not be revealed.
            raise NotFound(f"thread {thread_id}")

    async def stream(self, user_id: UUID, request: RunAgentInput) -> AsyncIterator[BaseEvent]:
        """Caller has already run `authorize`, so a refused owner is a 403 not a stream."""
        pending = await self._graph.pending_interrupt(user_id, request.thread_id)
        run_id = pending.run_id if pending else self._ids.new_id("run")
        yield RunStartedEvent(thread_id=request.thread_id, run_id=run_id)
        known: list[StepRecord] = []
        try:
            known = await self._steps.list_for_run(user_id, run_id)
            yield mapping.snapshot(known)
            outcome: AskInterrupt | None = None
            answer = _answer(request, pending) if pending else None
            if pending is not None and answer is None:
                # Reconnect (page reload): show the snapshot and the open question, run nothing.
                yield self._finish(request.thread_id, run_id, AskInterrupt(interrupt=pending))
                return
            signals = (
                self._graph.resume(user_id, pending, answer)
                if pending is not None and answer is not None
                else self._graph.start(user_id, request.thread_id, run_id, _last_user_text(request))
            )
            async for signal in signals:
                for event in self._signal_events(signal):
                    yield event
                if isinstance(signal, AskInterrupt):
                    outcome = signal
                async for event in self._side_events(user_id, run_id, known):
                    yield event
                known = await self._steps.list_for_run(user_id, run_id)
        except HarnessError as error:
            yield RunErrorEvent(message=str(error), code=type(error).__name__)
            return
        yield self._finish(request.thread_id, run_id, outcome)

    async def _side_events(
        self, user_id: UUID, run_id: str, before: list[StepRecord]
    ) -> AsyncIterator[BaseEvent]:
        for harness_event in self._buffer.take(run_id):
            yield mapping.custom(harness_event)
        after = await self._steps.list_for_run(user_id, run_id)
        change = mapping.delta(before, after)
        if change is not None:
            yield change

    def _signal_events(self, signal: GraphSignal) -> list[BaseEvent]:
        match signal:
            case TextReply():
                return [
                    TextMessageStartEvent(message_id=signal.message_id, role="assistant"),
                    TextMessageContentEvent(message_id=signal.message_id, delta=signal.text),
                    TextMessageEndEvent(message_id=signal.message_id),
                ]
            case CustomSignal():
                return [AgCustom(name=signal.name, value=signal.value)]
            case AskInterrupt():
                return []

    def _finish(self, thread_id: str, run_id: str, ask: AskInterrupt | None) -> RunFinishedEvent:
        if ask is None:
            return RunFinishedEvent(
                thread_id=thread_id, run_id=run_id, outcome=RunFinishedSuccessOutcome()
            )
        p = ask.interrupt
        card = Interrupt(
            id=p.interrupt_id,
            reason=p.reason,
            message=p.message,
            metadata={"run_id": p.run_id, **p.payload},
        )
        return RunFinishedEvent(
            thread_id=thread_id,
            run_id=run_id,
            outcome=RunFinishedInterruptOutcome(interrupts=[card]),
        )
