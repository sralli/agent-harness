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
from harness.api.agui.artifact_view import ArtifactAnnouncer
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
from harness.ports import ArtifactStore, IdFactory, StepStore


class EmptyRequest(HarnessError):
    """A new run was asked for without a user message."""


def _last_user_text(request: RunAgentInput) -> str | None:
    for message in reversed(request.messages):
        if message.role == "user" and isinstance(message.content, str) and message.content.strip():
            return message.content
    return None


_HISTORY_TURNS = 6


def _history(request: RunAgentInput) -> list[dict[str, str]]:
    """The text turns before the newest user message, as AG-UI clients send them. Data the
    client holds about its own conversation: it only helps routing, it grants nothing."""
    turns = [
        {"role": m.role, "text": m.content.strip()}
        for m in request.messages
        if m.role in ("user", "assistant") and isinstance(m.content, str) and m.content.strip()
    ]
    if turns and turns[-1]["role"] == "user":
        turns = turns[:-1]
    return turns[-_HISTORY_TURNS:]


def _answer(request: RunAgentInput, pending: PendingInterrupt) -> JsonValue | None:
    """The person's answer, or None when the request carries none (a reload reconnecting)."""
    for entry in request.resume or []:
        if entry.interrupt_id == pending.interrupt_id and entry.payload is not None:
            return entry.payload
    return _last_user_text(request)


class AguiService:
    def __init__(
        self,
        graph: RootGraph,
        steps: StepStore,
        owners: ThreadOwnership,
        buffer: RunEventBuffer,
        ids: IdFactory,
        artifacts: ArtifactStore,
    ) -> None:
        self._announcer = ArtifactAnnouncer(artifacts)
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
        """Caller has already run `authorize`, so another user's thread is a 404, not a stream."""
        pending = await self._graph.pending_interrupt(user_id, request.thread_id)
        run_id = pending.run_id if pending else self._ids.new_id("run")
        yield RunStartedEvent(thread_id=request.thread_id, run_id=run_id)
        known: list[StepRecord] = []
        announced: set[tuple[str, int]] = set()
        outcome: AskInterrupt | None = None
        try:
            known = await self._steps.list_for_run(user_id, run_id)
            yield mapping.snapshot(known)
            answer = _answer(request, pending) if pending else None
            if pending is not None and answer is None:
                # Reconnect (page reload): show the snapshot and the open question, run nothing.
                yield self._finish(request.thread_id, run_id, AskInterrupt(interrupt=pending))
                return
            if pending is not None and answer is not None:
                signals = self._graph.resume(user_id, pending, answer)
            else:
                message = _last_user_text(request)
                if message is None:
                    raise EmptyRequest("a new run needs a user message")
                signals = self._graph.start(
                    user_id, request.thread_id, run_id, message, _history(request)
                )
            async for signal in signals:
                for event in self._signal_events(signal):
                    yield event
                if isinstance(signal, AskInterrupt):
                    outcome = signal
                events, known = await self._drain(user_id, run_id, known, announced)
                for event in events:
                    yield event
            # Whatever the graph wrote after its last signal (final step row, last events).
            events, known = await self._drain(user_id, run_id, known, announced)
            for event in events:
                yield event
            yield self._finish(request.thread_id, run_id, outcome)
        except HarnessError as error:
            events, known = await self._drain(user_id, run_id, known, announced)
            for event in events:
                yield event
            yield RunErrorEvent(message=str(error), code=type(error).__name__)
            return
        finally:
            self._buffer.take(run_id)  # nothing may leak into the next request on this run

    async def _drain(
        self, user_id: UUID, run_id: str, before: list[StepRecord], announced: set[tuple[str, int]]
    ) -> tuple[list[BaseEvent], list[StepRecord]]:
        """Buffered harness events, then the step delta; returns the steps now known."""
        events: list[BaseEvent] = [mapping.custom(e) for e in self._buffer.take(run_id)]
        after = await self._steps.list_for_run(user_id, run_id)
        events += await self._announcer.announce(user_id, run_id, before, after, announced)
        change = mapping.delta(before, after)
        if change is not None:
            events.append(change)
        return events, after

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
