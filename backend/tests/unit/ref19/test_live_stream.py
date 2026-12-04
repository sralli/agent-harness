"""REF19: the run's events reach the client while it runs, text streams word by word, and Stop and
a closed connection end the work and keep the run."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import httpx
from ag_ui.core import BaseEvent, RunAgentInput
from fastapi import FastAPI
from tests.support import ALICE, T0
from tests.unit.test_agui import FakeGraph, Owners
from tests.unit.test_chat_endpoint import Chat

from harness.adapters.memory import MemoryArtifactStore, MemoryRunStore, MemoryStepStore, UuidIds
from harness.api.agui import AguiService, RunEventBuffer, build_router
from harness.api.agui.run_stopper import RunStopper
from harness.api.agui.seams import GraphSignal, TextStream
from harness.api.agui.sse import with_heartbeat
from harness.domain.records import RunRecord
from harness.domain.results import HarnessEvent
from harness.domain.types import EventKind, RunStatus, StepStatus


def _request(text: str = "go") -> RunAgentInput:
    return RunAgentInput.model_validate(
        {
            "threadId": "t1",
            "runId": "c",
            "state": {},
            "tools": [],
            "context": [],
            "forwardedProps": {},
            "messages": [{"id": "u", "role": "user", "content": text}],
        }  # fmt: skip
    )


class SlowGraph(FakeGraph):
    """Two steps with a pause between them; `second_started` is when the second row is written."""

    def __init__(self, steps: MemoryStepStore, buffer: RunEventBuffer) -> None:
        super().__init__(steps, buffer)
        self.second_started: float | None = None
        self.closed = False

    async def start(
        self, user_id: UUID, thread_id: str, run_id: str, message: str,
        history: list[dict[str, str]] | None = None,
    ) -> AsyncIterator[GraphSignal]:  # fmt: skip
        try:
            await self._step(user_id, run_id, f"{run_id}-s1", StepStatus.DONE)
            await self.buffer.emit(
                HarnessEvent(
                    kind=EventKind.TOOL_CALL,
                    user_id=user_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    at=T0,
                    payload={"call_key": "k1", "step_id": f"{run_id}-s1", "tool": "web.fetch"},
                )
            )
            await asyncio.sleep(0.4)  # the graph is busy; nothing is yielded
            self.second_started = time.monotonic()
            await self._step(user_id, run_id, f"{run_id}-s2", StepStatus.RUNNING)
            yield TextStream(message_id="m1", text="one two three four five six seven eight")
            await asyncio.sleep(10)
        finally:
            self.closed = True


def rig() -> tuple[AguiService, SlowGraph]:
    steps, buffer = MemoryStepStore(), RunEventBuffer()
    graph = SlowGraph(steps, buffer)
    service = AguiService(graph, steps, Owners(), buffer, UuidIds(), MemoryArtifactStore(), 0.0)
    return service, graph


async def test_the_first_steps_events_arrive_before_the_second_step_starts() -> None:
    service, graph = rig()
    seen: list[tuple[str, float]] = []
    async with aclosing(service.stream(ALICE, _request())) as stream:  # leaving cancels the work
        async for event in stream:
            name = getattr(event, "name", "") or event.type.value
            seen.append((name, time.monotonic()))
            if len(seen) >= 4 and graph.second_started is not None:
                break
    assert graph.closed
    by_name = dict(seen)
    assert graph.second_started is not None
    assert by_name["STATE_DELTA"] < graph.second_started  # the row of step 1 came while it paused
    assert by_name["tool.call"] < graph.second_started  # and so did its tool call


async def test_a_reply_streams_as_chunks_of_one_message_and_stop_keeps_the_partial_text() -> None:
    service, graph = rig()
    run_id = ""
    chunks: list[str] = []
    events: list[BaseEvent] = []
    async for event in service.stream(ALICE, _request()):
        events.append(event)
        if event.type.value == "RUN_STARTED":
            run_id = event.model_dump()["run_id"]
        if event.type.value == "TEXT_MESSAGE_CONTENT":
            chunks.append(event.model_dump()["delta"])
            if len(chunks) == 3:
                service.stop(ALICE, run_id)
    kinds = [e.type.value for e in events]
    assert "".join(chunks) == "one two three "  # the words sent so far stay
    assert kinds.count("TEXT_MESSAGE_END") == 1 and kinds[-1] == "RUN_FINISHED"
    assert [e.model_dump()["name"] for e in events if e.type.value == "CUSTOM"][-1] == "run.stopped"
    assert graph.closed


async def test_a_closed_connection_stops_the_work() -> None:
    service, graph = rig()
    stream = cast(AsyncGenerator[BaseEvent, None], service.stream(ALICE, _request()))
    async for event in stream:
        if event.type.value == "STATE_DELTA":
            break
    await stream.aclose()
    assert graph.closed
    assert not service._live  # pyright: ignore[reportPrivateUsage]


async def test_an_http_disconnect_cancels_the_work_and_marks_the_run_stopped() -> None:
    """The ASGI call itself: the client sends `http.disconnect` while the run works."""
    steps, buffer, runs = MemoryStepStore(), RunEventBuffer(), MemoryRunStore()
    graph = SlowGraph(steps, buffer)
    stopper = RunStopper(runs, steps, SimpleNamespace(now=lambda: T0))  # type: ignore[arg-type]
    service = AguiService(
        graph, steps, Owners(), buffer, UuidIds(), MemoryArtifactStore(), 0.0, stopper=stopper
    )
    app = FastAPI()
    app.include_router(build_router(service, steps, runs, None, None, lambda: ALICE))  # type: ignore[arg-type]
    body = json.dumps(_request().model_dump(by_alias=True)).encode()
    gone = asyncio.Event()
    sent: list[dict[str, Any]] = []
    delivered = False

    async def receive() -> dict[str, Any]:  # Any: ASGI message
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        await gone.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:  # Any: ASGI message
        sent.append(message)

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
        "path": "/agui", "raw_path": b"/agui", "query_string": b"", "scheme": "http",
        "headers": [(b"content-type", b"application/json"), (b"accept", b"text/event-stream")],
        "server": ("t", 80), "client": ("c", 1),
    }  # fmt: skip
    call = asyncio.create_task(app(scope, receive, send))  # type: ignore[arg-type]
    for _ in range(100):
        await asyncio.sleep(0.02)
        if service._live:  # pyright: ignore[reportPrivateUsage]
            break
    run_id = next(iter(service._live))  # pyright: ignore[reportPrivateUsage]
    await runs.put(
        RunRecord(
            run_id=run_id, thread_id="t1", user_id=ALICE, agent="research",
            status=RunStatus.RUNNING, created_at=T0, updated_at=T0,
        )
    )  # fmt: skip
    gone.set()  # the page closes
    await asyncio.wait_for(call, 5)
    stored = None
    for _ in range(100):  # the server finishes its clean-up just after the response ends
        stored = await runs.get(ALICE, run_id)
        if stored is not None and stored.status is RunStatus.STOPPED:
            break
        await asyncio.sleep(0.02)
    assert graph.closed and not service._live  # pyright: ignore[reportPrivateUsage]
    assert stored is not None and stored.status is RunStatus.STOPPED


async def test_the_stop_route_and_the_stream_headers() -> None:
    service, graph = rig()
    steps = service._steps  # pyright: ignore[reportPrivateUsage]
    app = FastAPI()
    app.include_router(
        build_router(service, steps, MemoryRunStore(), None, None, lambda: ALICE)  # type: ignore[arg-type]
    )
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    assert (await client.post("/agui/runs/none/stop")).status_code == 404
    body = _request().model_dump(by_alias=True)
    stream = asyncio.create_task(client.post("/agui", json=body))
    for _ in range(100):
        await asyncio.sleep(0.02)
        if service._live:  # pyright: ignore[reportPrivateUsage]
            break
    run_id = next(iter(service._live))  # pyright: ignore[reportPrivateUsage]
    assert (await client.post(f"/agui/runs/{run_id}/stop")).status_code == 204
    response = await stream
    assert response.headers["x-accel-buffering"] == "no"
    assert "no-cache" in response.headers["cache-control"]
    assert "run.stopped" in response.text
    assert graph.closed


async def test_a_quiet_stream_gets_a_comment_frame() -> None:
    async def slow() -> AsyncIterator[str]:
        await asyncio.sleep(0.25)
        yield "data: x\n\n"

    frames = [f async for f in with_heartbeat(slow(), 0.1)]
    assert frames[0] == ": keep-alive\n\n" and frames[-1] == "data: x\n\n"


async def test_stopping_a_real_run_marks_it_stopped_and_keeps_it() -> None:
    chat = Chat()
    started = asyncio.Event()

    async def hang(*_: Any, **__: Any) -> dict[str, Any]:  # Any: LangGraph state dict
        started.set()
        await asyncio.sleep(30)
        return {}

    loop = chat.stack.graph._loop  # pyright: ignore[reportPrivateUsage]
    loop._graph = SimpleNamespace(ainvoke=hang)  # type: ignore[assignment]  # pyright: ignore[reportPrivateUsage]
    service = AguiService(
        chat.stack.graph, chat.stack.steps, SimpleNamespace(claim=_claim), chat.stack.buffer,  # type: ignore[arg-type]
        chat.stack.ids, chat.stack.artifacts, 0.0,
    )  # fmt: skip
    seen: list[BaseEvent] = []
    run_id = ""

    async def drive() -> None:
        nonlocal run_id
        async for event in service.stream(ALICE, _request("Research occupancy sensing")):
            seen.append(event)
            if event.type.value == "RUN_STARTED":
                run_id = event.model_dump()["run_id"]

    task = asyncio.create_task(drive())
    await asyncio.wait_for(started.wait(), 5)
    service.stop(ALICE, run_id)
    await asyncio.wait_for(task, 5)
    run = await chat.stack.runs.get(ALICE, run_id)
    assert run is not None and run.status is RunStatus.STOPPED
    assert seen[-1].type.value == "RUN_FINISHED"


async def _claim(user_id: UUID, thread_id: str) -> bool:
    return True
