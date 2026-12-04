"""REF20: Stop and a closed page never half-finish an approval, never hide an open card, never
leave a run that looks crashed; any failure still ends the stream; one run has one stream."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import aclosing
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest
from ag_ui.core import BaseEvent, RunAgentInput
from tests.support import ALICE, BOB, T0
from tests.unit.ref19.test_live_stream import SlowGraph, _request
from tests.unit.test_agui import FakeGraph, Owners
from tests.unit.test_chat_endpoint import Chat, answer_gaps, interrupt_of

from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryRunStore,
    MemoryStepStore,
    UuidIds,
)
from harness.api.agui import AguiService, RunEventBuffer
from harness.api.agui.run_stopper import STOPPED_BLOCKER, RunStopper
from harness.api.agui.seams import GraphSignal, PendingInterrupt
from harness.api.agui.service import GENERIC_ERROR
from harness.api.owners import MemoryThreadOwners
from harness.core.approvals.fingerprint import send_key
from harness.domain.errors import NotFound
from harness.domain.records import RunRecord
from harness.domain.types import ApprovalStatus, RunStatus, StepStatus, VersionRef
from harness.ports import Clock

PATENT = "Review our patent disclosures: which deserve counsel review?"
RESEARCH = "Research who already solves room occupancy sensing."


class FixedClock:
    def now(self) -> Any:  # Any: datetime
        return T0


def service_for(chat: Chat, delay: float = 0.0) -> AguiService:
    stack = chat.stack
    return AguiService(
        stack.graph, stack.steps, MemoryThreadOwners(), stack.buffer, stack.ids,
        stack.artifacts, delay, stopper=RunStopper(stack.runs, stack.steps, stack.clock),
    )  # type: ignore[arg-type]  # fmt: skip


def request_with(thread: str, text: str | None = None, resume: dict[str, Any] | None = None):  # noqa: ANN201
    body: dict[str, Any] = {
        "threadId": thread, "runId": "c", "state": {}, "tools": [], "context": [],
        "forwardedProps": {}, "messages": [],
    }  # fmt: skip
    if text is not None:
        body["messages"] = [{"id": "u", "role": "user", "content": text}]
    if resume is not None:
        body["resume"] = [
            {"interruptId": resume["interruptId"], "status": "resolved", "payload": resume}
        ]
    return RunAgentInput.model_validate(body)


async def collect(service: AguiService, request: RunAgentInput) -> list[BaseEvent]:
    return [e async for e in service.stream(ALICE, request)]


def finished(events: list[BaseEvent]) -> dict[str, Any]:
    done = events[-1].model_dump(by_alias=False)
    assert events[-1].type.value == "RUN_FINISHED"
    return done


# 1. an approval is one unit, whatever happens to the stream -------------------------------------


async def approval_of(chat: Chat, thread: str) -> tuple[dict[str, Any], dict[str, Any]]:
    card = interrupt_of(await chat.say(thread, PATENT))
    chosen = {
        "kind": "answer",
        "interruptId": card["id"],
        "answer": {"first": "INV-1", "second": "INV-4"},
    }
    asked = interrupt_of(await chat.resume(thread, card, chosen))
    approval = await answer_gaps(chat, thread, asked)
    meta = approval["metadata"]
    return approval, {
        "kind": "approval", "interruptId": approval["id"], "approvalId": meta["approval_id"],
        "fingerprint": meta["fingerprint"], "decision": "approve",
    }  # fmt: skip


async def test_cancel_during_the_send_still_sends_exactly_once() -> None:
    chat = Chat()
    approval, decision = await approval_of(chat, "t-shield")
    firm, sent = chat.stack.firm, []
    real = firm.send

    async def slow_send(request: Any) -> Any:  # Any: DeliveryRequest
        await asyncio.sleep(0.05)  # the stream is cancelled while the firm is being called
        sent.append(request.key)
        return await real(request)

    firm.send = slow_send  # type: ignore[method-assign]
    pending = await chat.stack.graph.pending_interrupt(ALICE, "t-shield")
    assert pending is not None

    async def drive() -> None:
        async for _ in chat.stack.graph.resume(ALICE, pending, decision):
            pass

    task = asyncio.create_task(drive())
    await asyncio.sleep(0.01)  # decide is done, the send is under way
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    meta = approval["metadata"]
    done = await chat.stack.approvals.get(ALICE, meta["approval_id"])
    assert done is not None and done.status is ApprovalStatus.APPROVED
    packet = VersionRef(id=done.packet_id, version=done.packet_version)
    ledger = await chat.stack.ledger.get(ALICE, send_key(packet))
    assert ledger is not None and ledger.status.value == "sent"  # intent written and marked
    assert len(sent) == 1
    assert (
        await chat.stack.sender.send(ALICE, meta["approval_id"])
    ).delivery_id == ledger.delivery_id


async def test_a_second_cancel_cannot_cut_the_unit_short_either() -> None:
    chat = Chat()
    _, decision = await approval_of(chat, "t-shield2")
    real = chat.stack.firm.send

    async def slow_send(request: Any) -> Any:  # Any: DeliveryRequest
        await asyncio.sleep(0.05)
        return await real(request)

    chat.stack.firm.send = slow_send  # type: ignore[method-assign]
    pending = await chat.stack.graph.pending_interrupt(ALICE, "t-shield2")
    assert pending is not None

    async def drive() -> None:
        async for _ in chat.stack.graph.resume(ALICE, pending, decision):
            pass

    task = asyncio.create_task(drive())
    await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.sleep(0.005)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.2)  # the unit goes on by itself and ends
    done = await chat.stack.approvals.get(ALICE, decision["approvalId"])
    assert done is not None and done.status is ApprovalStatus.APPROVED
    assert await chat.stack.firm.query(
        send_key(VersionRef(id=done.packet_id, version=done.packet_version))
    )


async def test_stop_is_ignored_while_an_approval_answer_is_processed() -> None:
    chat = Chat()
    _, decision = await approval_of(chat, "t-prot")
    real = chat.stack.firm.send

    async def slow_send(request: Any) -> Any:  # Any: DeliveryRequest
        await asyncio.sleep(0.1)
        return await real(request)

    chat.stack.firm.send = slow_send  # type: ignore[method-assign]
    service = service_for(chat)
    events: list[BaseEvent] = []
    run_id = ""

    async def drive() -> None:
        nonlocal run_id
        async for e in service.stream(ALICE, request_with("t-prot", resume=decision)):
            events.append(e)
            if e.type.value == "RUN_STARTED":
                run_id = e.model_dump()["run_id"]

    task = asyncio.create_task(drive())
    await asyncio.sleep(0.03)
    service.stop(ALICE, run_id)  # no effect: the answer finishes first
    await asyncio.wait_for(task, 5)
    assert "run.stopped" not in [e.model_dump().get("name") for e in events]
    assert events[-1].model_dump()["outcome"]["type"] == "success"


# 2. Stop never hides a card the server still holds ---------------------------------------------


async def test_stop_during_the_report_call_keeps_the_selection_card_answerable() -> None:
    chat = Chat()
    started = asyncio.Event()

    async def hang(*_: Any, **__: Any) -> Any:  # Any: the report words
        started.set()
        await asyncio.sleep(30)

    chat.stack.graph._reports.words = hang  # type: ignore[method-assign]  # pyright: ignore[reportPrivateUsage]
    service = service_for(chat)
    seen: list[BaseEvent] = []
    run_id = ""

    async def drive() -> None:
        nonlocal run_id
        async for e in service.stream(ALICE, request_with("t-sel", PATENT)):
            seen.append(e)
            if e.type.value == "RUN_STARTED":
                run_id = e.model_dump()["run_id"]

    task = asyncio.create_task(drive())
    await asyncio.wait_for(started.wait(), 10)
    service.stop(ALICE, run_id)
    await asyncio.wait_for(task, 10)
    outcome = finished(seen)["outcome"]
    assert outcome["type"] == "interrupt"  # the server's own terminal event carries the card
    card = outcome["interrupts"][0]
    assert card["id"].startswith("select-")
    run = await chat.stack.runs.get(ALICE, run_id)
    assert (
        run is not None and run.status is RunStatus.BLOCKED
    )  # the loop had finished at the selection gate: nothing to stop

    # typed text is not the selection answer: the card stays open and nothing is recorded
    typed = await collect(service_for(chat), request_with("t-sel", "INV-1"))
    assert typed[-1].type.value == "RUN_ERROR" and typed[-1].model_dump()["code"] == "BadAnswer"
    still = await chat.stack.graph.pending_interrupt(ALICE, "t-sel")
    assert still is not None and still.interrupt_id == card["id"]

    # and the card still answers: the selection goes through
    chosen = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    after = await collect(service_for(chat), request_with("t-sel", resume=chosen))
    assert finished(after)["outcome"]["type"] == "interrupt"


async def test_a_reconnect_with_nothing_open_ends_quietly() -> None:
    chat = Chat()
    events = await collect(service_for(chat), request_with("t-none"))
    assert [e.type.value for e in events] == ["RUN_STARTED", "STATE_SNAPSHOT", "RUN_FINISHED"]
    assert finished(events)["outcome"]["type"] == "success"


# 3. anything that fails still ends the stream ---------------------------------------------------


class ExplodingGraph(FakeGraph):
    async def start(  # type: ignore[override]
        self, user_id: UUID, thread_id: str, run_id: str, message: str,
        history: list[dict[str, str]] | None = None,
    ) -> AsyncIterator[GraphSignal]:  # fmt: skip
        await self._step(user_id, run_id, f"{run_id}-s1", StepStatus.RUNNING)
        raise RuntimeError("secret detail that must not reach the page")
        yield  # pragma: no cover


async def test_an_unexpected_error_ends_the_stream_with_a_plain_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    steps, buffer = MemoryStepStore(), RunEventBuffer()
    service = AguiService(
        ExplodingGraph(steps, buffer),
        steps,
        Owners(),
        buffer,
        UuidIds(),
        MemoryArtifactStore(),
        0.0,
    )
    events = await asyncio.wait_for(collect(service, _request()), 5)  # it ends, it does not hang
    last = events[-1].model_dump()
    assert last["type"] == "RUN_ERROR" and last["message"] == GENERIC_ERROR
    assert "secret detail" not in last["message"]
    assert "secret detail" in caplog.text  # logged for the person who runs it


# 4. a stopped run is not a crashed run ----------------------------------------------------------


def run_record(run_id: str, status: RunStatus = RunStatus.RUNNING) -> RunRecord:
    return RunRecord(
        run_id=run_id, thread_id="t1", user_id=ALICE, agent="research", status=status,
        created_at=T0, updated_at=T0,
    )  # fmt: skip


async def test_stop_marks_the_run_stopped_closes_running_steps_and_skips_recovery() -> None:
    steps, buffer, runs = MemoryStepStore(), RunEventBuffer(), MemoryRunStore()
    graph = SlowGraph(steps, buffer)
    clock: Clock = FixedClock()  # type: ignore[assignment]
    service = AguiService(
        graph, steps, Owners(), buffer, UuidIds(), MemoryArtifactStore(), 0.0,
        stopper=RunStopper(runs, steps, clock),
    )  # fmt: skip
    run_id = ""
    seen: list[BaseEvent] = []

    async def drive() -> None:
        nonlocal run_id
        async for e in service.stream(ALICE, _request()):
            seen.append(e)
            if e.type.value == "RUN_STARTED":
                run_id = e.model_dump()["run_id"]
                await runs.put(run_record(run_id))
            if e.type.value == "TEXT_MESSAGE_CONTENT":
                service.stop(ALICE, run_id)

    await asyncio.wait_for(drive(), 10)
    run = await runs.get(ALICE, run_id)
    assert run is not None and run.status is RunStatus.STOPPED
    assert await runs.list_unfinished() == []  # boot recovery leaves it alone
    rows = {s.step_id: s for s in await steps.list_for_run(ALICE, run_id)}
    second = rows[f"{run_id}-s2"]
    assert second.status is StepStatus.FAILED and second.blocker == STOPPED_BLOCKER
    assert rows[f"{run_id}-s1"].status is StepStatus.DONE
    deltas = [e for e in seen if e.type.value == "STATE_DELTA"]
    assert any(  # the page was told, so a reload and the live view agree
        op["value"]["blocker"] == STOPPED_BLOCKER for d in deltas for op in d.model_dump()["delta"]
    )


async def test_the_stopper_keeps_waiting_steps_and_finished_runs() -> None:
    steps, runs = MemoryStepStore(), MemoryRunStore()
    await runs.put(run_record("r-done", RunStatus.DONE))
    await runs.put(run_record("r-live"))
    graph = FakeGraph(steps, RunEventBuffer())
    await graph._step(ALICE, "r-done", "w", StepStatus.WAITING)  # pyright: ignore[reportPrivateUsage]
    await graph._step(ALICE, "r-live", "x", StepStatus.RUNNING)  # pyright: ignore[reportPrivateUsage]
    stopper = RunStopper(runs, steps, FixedClock())  # type: ignore[arg-type]
    await stopper.stop(ALICE, "r-done")
    await stopper.stop(ALICE, "r-live")
    await stopper.stop(ALICE, "r-live")  # twice is the same
    done = await runs.get(ALICE, "r-done")
    live = await runs.get(ALICE, "r-live")
    assert done is not None and done.status is RunStatus.DONE
    assert live is not None and live.status is RunStatus.STOPPED
    assert (await steps.list_for_run(ALICE, "r-done"))[
        0
    ].status is StepStatus.WAITING  # its card is open
    assert (await steps.list_for_run(ALICE, "r-live"))[0].status is StepStatus.FAILED


async def test_a_real_run_stopped_in_its_loop_is_stopped_not_crashed() -> None:
    chat = Chat()
    started = asyncio.Event()

    async def hang(*_: Any, **__: Any) -> dict[str, Any]:  # Any: LangGraph state dict
        started.set()
        await asyncio.sleep(30)
        return {}

    chat.stack.graph._loop._graph = SimpleNamespace(ainvoke=hang)  # type: ignore[assignment]  # pyright: ignore[reportPrivateUsage]
    service = service_for(chat)
    run_id = ""

    async def drive() -> None:
        nonlocal run_id
        async for e in service.stream(ALICE, request_with("t-hang", RESEARCH)):
            if e.type.value == "RUN_STARTED":
                run_id = e.model_dump()["run_id"]

    task = asyncio.create_task(drive())
    await asyncio.wait_for(started.wait(), 5)
    service.stop(ALICE, run_id)
    await asyncio.wait_for(task, 5)
    run = await chat.stack.runs.get(ALICE, run_id)
    assert run is not None and run.status is RunStatus.STOPPED
    assert await chat.stack.runs.list_unfinished() == []
    history = await chat.http.get(f"/runs/{run_id}/history")
    assert history.json()["run_status"] == "stopped"


# 7. Stop in the middle of the words keeps the details -------------------------------------------


async def test_stop_in_the_middle_of_the_words_keeps_the_report() -> None:
    chat = Chat()
    service = service_for(chat, 0.01)
    run_id, chunks = "", 0
    seen: list[BaseEvent] = []
    async with aclosing(service.stream(ALICE, request_with("t-words", RESEARCH))) as stream:
        async for e in stream:
            seen.append(e)
            if e.type.value == "RUN_STARTED":
                run_id = e.model_dump()["run_id"]
            if e.type.value == "TEXT_MESSAGE_CONTENT":
                chunks += 1
                if chunks == 3:
                    service.stop(ALICE, run_id)
    names = [e.model_dump().get("name") for e in seen]
    assert "report.ready" in names and "artifact.saved" in names
    kinds = [e.type.value for e in seen]
    first_word = kinds.index("TEXT_MESSAGE_CONTENT")
    assert names.index("report.ready") < first_word  # the targets exist before any marker prints
    assert [n for n in names if n == "run.stopped"] and kinds[-1] == "RUN_FINISHED"


# 9. one stream per run --------------------------------------------------------------------------


class SlowAnswer(FakeGraph):
    async def resume(  # type: ignore[override]
        self,
        user_id: UUID,
        pending: PendingInterrupt,
        answer: Any,  # noqa: ANN401
    ) -> AsyncIterator[GraphSignal]:
        await asyncio.sleep(0.2)
        async for s in super().resume(user_id, pending, answer):
            yield s


async def test_a_second_stream_for_the_same_run_is_refused_cleanly() -> None:
    steps, buffer = MemoryStepStore(), RunEventBuffer()
    graph = SlowAnswer(steps, buffer)
    service = AguiService(graph, steps, Owners(), buffer, UuidIds(), MemoryArtifactStore(), 0.0)
    await collect(service, _request("go"))  # the run pauses on a question
    first = asyncio.create_task(collect(service, _request("answer one")))
    await asyncio.sleep(0.05)
    second = await collect(service, _request("answer two"))
    assert second[-1].type.value == "RUN_ERROR" and second[-1].model_dump()["code"] == "RunBusy"
    assert len(service._live) == 1  # pyright: ignore[reportPrivateUsage]  # the first is untouched
    done = await first
    assert done[-1].model_dump()["outcome"]["type"] == "success"
    assert graph.answers == ["answer one"]


# 10. another user's run -------------------------------------------------------------------------


async def test_stop_of_another_users_run_looks_missing_and_changes_nothing() -> None:
    steps, buffer = MemoryStepStore(), RunEventBuffer()
    graph = SlowGraph(steps, buffer)
    service = AguiService(graph, steps, Owners(), buffer, UuidIds(), MemoryArtifactStore(), 0.0)
    run_id = ""
    ready = asyncio.Event()
    seen: list[BaseEvent] = []

    async def drive() -> None:
        nonlocal run_id
        async for e in service.stream(ALICE, _request()):
            seen.append(e)
            if e.type.value == "RUN_STARTED":
                run_id = e.model_dump()["run_id"]
            if e.type.value == "STATE_DELTA":
                ready.set()

    task = asyncio.create_task(drive())
    await asyncio.wait_for(ready.wait(), 5)
    with pytest.raises(NotFound):
        service.stop(BOB, run_id)  # a real run, owned by Alice
    assert not task.done() and not graph.closed  # Bob's call did nothing
    service.stop(ALICE, run_id)
    await asyncio.wait_for(task, 5)
    assert graph.closed and "run.stopped" in [e.model_dump().get("name") for e in seen]
