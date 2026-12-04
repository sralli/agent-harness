"""One AG-UI request: verify owner, resume a pending interrupt or start a run, stream events."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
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
from harness.api.agui.run_stopper import RunStopper
from harness.api.agui.seams import (
    AskInterrupt,
    CustomSignal,
    GraphSignal,
    PendingInterrupt,
    RootGraph,
    TextReply,
    TextStream,
    ThreadOwnership,
)
from harness.api.threads.recorder import TurnLog
from harness.domain.errors import HarnessError, NotFound
from harness.domain.records import StepRecord
from harness.ports import ArtifactStore, IdFactory, StepStore

log = logging.getLogger("harness.agui")
GENERIC_ERROR = "Something went wrong; the run was stopped. You can try again."


class EmptyRequest(HarnessError):
    """A new run was asked for without a user message."""


class RunBusy(HarnessError):
    """Another request is already working on this run."""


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


POLL_SECONDS = 0.1  # how often the stream looks at the step rows and events while a run works
WORD_DELAY = 0.008  # between the words of a streamed reply, so the text arrives as it is written
WORDS = re.compile(r"\S+\s*")


@dataclass
class _Live:
    """A run this process is driving: whose it is and the task doing its work."""

    user_id: UUID
    task: asyncio.Task[None]
    stopped: bool = False
    protected: bool = False  # an approval or selection answer: Stop waits for it to finish


async def _close(signals: AsyncIterator[GraphSignal]) -> None:
    close = getattr(signals, "aclose", None)
    if close is not None:
        await close()


async def _produce(
    signals: AsyncIterator[GraphSignal], queue: asyncio.Queue[GraphSignal | None]
) -> None:
    """Run the graph. Each signal waits until the stream has sent it and read the rows it left,
    so events keep the order the graph wrote them in while the stream stays free to poll."""
    try:
        async for signal in signals:
            await queue.put(signal)
            await queue.join()
    finally:  # a cancel closes the graph's generator too
        await _close(signals)
    await queue.put(None)


class AguiService:
    def __init__(
        self,
        graph: RootGraph,
        steps: StepStore,
        owners: ThreadOwnership,
        buffer: RunEventBuffer,
        ids: IdFactory,
        artifacts: ArtifactStore,
        word_delay: float = WORD_DELAY,
        stopper: RunStopper | None = None,
        log: TurnLog | None = None,
    ) -> None:
        self._log = log
        self._stopper = stopper
        self._announcer = ArtifactAnnouncer(artifacts)
        self._graph = graph
        self._steps = steps
        self._owners = owners
        self._buffer = buffer
        self._ids = ids
        self._word_delay = word_delay
        self._live: dict[str, _Live] = {}

    async def authorize(self, user_id: UUID, thread_id: str) -> None:
        if not await self._owners.claim(user_id, thread_id):
            # Same error as a missing thread: another user's thread must not be revealed.
            raise NotFound(f"thread {thread_id}")

    def stop(self, user_id: UUID, run_id: str) -> None:
        """Cancel the work of a run this process is driving. The run stays resumable: its
        checkpoint and rows are kept, and the stream ends with the text sent so far."""
        live = self._live.get(run_id)
        if live is None or live.user_id != user_id:
            raise NotFound(f"run {run_id}")  # another user's run looks like a missing one
        if live.protected:  # half an approval or a selection must not be left behind
            return
        live.stopped = True
        live.task.cancel()

    async def stream(self, user_id: UUID, request: RunAgentInput) -> AsyncGenerator[BaseEvent]:
        """The events of one request. What the chat shows is stored as it is sent (the thread's
        turns), so a reload or a switch to this chat shows the whole conversation again."""
        recorder = None if self._log is None else self._log.recorder(user_id, request)
        try:
            async with aclosing(self._events(user_id, request)) as events:  # closes with this one
                async for event in events:
                    if recorder is not None:
                        await recorder.observe(event)
                    yield event
        finally:
            if recorder is not None:  # a closing connection cancels this code: finish on a task
                await asyncio.shield(asyncio.ensure_future(recorder.close()))

    async def _events(self, user_id: UUID, request: RunAgentInput) -> AsyncGenerator[BaseEvent]:
        """Caller has already run `authorize`, so another user's thread is a 404, not a stream."""
        pending = await self._graph.pending_interrupt(user_id, request.thread_id)
        run_id = pending.run_id if pending else self._ids.new_id("run")
        yield RunStartedEvent(thread_id=request.thread_id, run_id=run_id)
        known: list[StepRecord] = []
        announced: set[tuple[str, int]] = set()
        outcome: AskInterrupt | None = None
        live: _Live | None = None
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
                if message is None and not request.messages and not request.resume:
                    # A reconnect with nothing open (the page lost a stream): the run is over.
                    yield self._finish(request.thread_id, run_id, None)
                    return
                if message is None:
                    raise EmptyRequest("a new run needs a user message")
                signals = self._graph.start(
                    user_id, request.thread_id, run_id, message, _history(request)
                )
            if run_id in self._live:  # a second answer or tab for the same run
                await _close(signals)
                raise RunBusy("this run is already being worked on")
            queue: asyncio.Queue[GraphSignal | None] = asyncio.Queue(maxsize=1)
            live = _Live(user_id, asyncio.create_task(_produce(signals, queue)))
            live.protected = (
                pending is not None
                and answer is not None
                and (pending.reason == "approval" or pending.interrupt_id.startswith("select-"))
            )
            self._live[run_id] = live
            while True:
                try:
                    signal = await asyncio.wait_for(queue.get(), POLL_SECONDS)
                except TimeoutError:
                    signal = None
                    # The graph is busy: send what it wrote so far (rows, tool calls, tables).
                    events, known = await self._drain(user_id, run_id, known, announced)
                    for event in events:
                        yield event
                    if live.task.done() and queue.empty():
                        break
                    continue
                if signal is None:
                    queue.task_done()
                    break
                async for event in self._signal_events(signal, live):
                    yield event
                if isinstance(signal, AskInterrupt):
                    outcome = signal
                events, known = await self._drain(user_id, run_id, known, announced)
                for event in events:
                    yield event
                queue.task_done()
            await asyncio.wait({live.task})
            if live.task.cancelled():
                if self._stopper is not None:
                    await self._stopper.stop(user_id, run_id)
                events, known = await self._drain(user_id, run_id, known, announced)
                for event in events:
                    yield event
                yield AgCustom(name="run.stopped", value={"run_id": run_id})
                # A card that was open before Stop is still open: the page must keep showing it.
                still = await self._graph.pending_interrupt(user_id, request.thread_id)
                yield self._finish(
                    request.thread_id, run_id, AskInterrupt(interrupt=still) if still else None
                )
                return
            live.task.result()  # a failure of the graph is raised here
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
        except Exception:
            # Anything else must still end the stream: a hung page is worse than a plain message.
            log.exception("the run %s failed", run_id)
            events, known = await self._drain(user_id, run_id, known, announced)
            for event in events:
                yield event
            yield RunErrorEvent(message=GENERIC_ERROR, code="InternalError")
            return
        finally:
            if live is not None:
                if self._live.get(run_id) is live:
                    del self._live[run_id]
                if not live.task.done():  # the client went away: stop the work, keep the run
                    live.task.cancel()
                # A closing connection cancels this code again and again; the clean-up runs on
                # its own task so the run is still marked stopped and its steps closed.
                await asyncio.shield(asyncio.ensure_future(self._settle(user_id, run_id, live)))
            self._buffer.take(run_id)  # nothing may leak into the next request on this run

    async def _settle(self, user_id: UUID, run_id: str, live: _Live) -> None:
        await asyncio.gather(live.task, return_exceptions=True)
        if live.task.cancelled() and self._stopper is not None:
            await self._stopper.stop(user_id, run_id)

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

    async def _signal_events(self, signal: GraphSignal, live: _Live) -> AsyncIterator[BaseEvent]:
        match signal:
            case TextReply():
                yield TextMessageStartEvent(message_id=signal.message_id, role="assistant")
                yield TextMessageContentEvent(message_id=signal.message_id, delta=signal.text)
                yield TextMessageEndEvent(message_id=signal.message_id)
            case TextStream():
                yield TextMessageStartEvent(message_id=signal.message_id, role="assistant")
                for word in WORDS.findall(signal.text):
                    if live.stopped:  # Stop: the words already sent stay, the message ends here
                        break
                    yield TextMessageContentEvent(message_id=signal.message_id, delta=word)
                    await asyncio.sleep(self._word_delay)
                yield TextMessageEndEvent(message_id=signal.message_id)
            case CustomSignal():
                yield AgCustom(name=signal.name, value=signal.value)
            case AskInterrupt():
                return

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
