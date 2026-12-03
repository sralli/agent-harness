"""WP02 acceptance tests: AG-UI endpoint, resume, ordering, history."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from pydantic import JsonValue
from tests.support import ALICE, BOB, T0

from harness.adapters.memory import MemoryRunStore, MemoryStepStore, UuidIds
from harness.api.agui import AguiService, RunEventBuffer, build_router
from harness.api.agui.seams import (
    AskInterrupt,
    GraphSignal,
    PendingInterrupt,
    TextReply,
)
from harness.domain.records import RunRecord, StepRecord
from harness.domain.results import HarnessEvent
from harness.domain.types import EventKind, RunStatus, StepStatus


class Owners:
    def __init__(self) -> None:
        self.table: dict[str, UUID] = {}

    async def claim(self, user_id: UUID, thread_id: str) -> bool:
        return self.table.setdefault(thread_id, user_id) == user_id


class FakeGraph:
    """Stands in for the root graph: records which path was taken and writes step records."""

    def __init__(self, steps: MemoryStepStore, buffer: RunEventBuffer) -> None:
        self.steps, self.buffer = steps, buffer
        self.pending: PendingInterrupt | None = None
        self.calls: list[str] = []
        self.answers: list[JsonValue] = []

    async def pending_interrupt(self, user_id: UUID, thread_id: str) -> PendingInterrupt | None:
        return self.pending

    async def _step(self, user: UUID, run_id: str, step_id: str, status: StepStatus) -> None:
        await self.steps.append(
            StepRecord(
                step_id=step_id,
                run_id=run_id,
                thread_id="t1",
                user_id=user,
                agent="research",
                phase="scope",
                status=status,
                started_at=T0,
            )
        )

    async def start(
        self, user_id: UUID, thread_id: str, run_id: str, message: str
    ) -> AsyncIterator[GraphSignal]:
        self.calls.append(f"start:{run_id}")
        await self._step(user_id, run_id, f"{run_id}-s1", StepStatus.RUNNING)
        yield TextReply(message_id="m1", text="Which region?")
        await self._step(user_id, run_id, f"{run_id}-s1", StepStatus.WAITING)
        await self.buffer.emit(
            HarnessEvent(
                kind=EventKind.ARTIFACT_SAVED,
                user_id=user_id,
                run_id=run_id,
                thread_id=thread_id,
                at=T0,
                payload={"artifact_id": "a1"},
            )
        )
        pending = PendingInterrupt(run_id=run_id, interrupt_id="i1", reason="question")
        self.pending = pending
        yield AskInterrupt(interrupt=pending)

    async def resume(
        self, user_id: UUID, pending: PendingInterrupt, answer: JsonValue
    ) -> AsyncIterator[GraphSignal]:
        self.calls.append(f"resume:{pending.run_id}:{answer}")
        self.answers.append(answer)
        self.pending = None
        await self._step(user_id, pending.run_id, f"{pending.run_id}-s1", StepStatus.DONE)
        yield TextReply(message_id="m2", text="Thanks")


class Rig:
    def __init__(self) -> None:
        self.steps, self.runs, self.buffer = MemoryStepStore(), MemoryRunStore(), RunEventBuffer()
        self.graph = FakeGraph(self.steps, self.buffer)
        self.user = ALICE
        self.service = service = AguiService(
            self.graph, self.steps, Owners(), self.buffer, UuidIds()
        )
        app = FastAPI()
        app.include_router(build_router(service, self.steps, self.runs, lambda: self.user))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")

    async def post(self, text: str, thread: str = "t1") -> list[dict[str, Any]]:
        body = {
            "threadId": thread,
            "runId": "client",
            "state": {},
            "tools": [],
            "context": [],
            "forwardedProps": {},
            "messages": [{"id": "u", "role": "user", "content": text}],
        }
        resp = await self.client.post("/agui", json=body, headers={"accept": "text/event-stream"})
        assert resp.status_code == 200
        return [
            json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")
        ]


@pytest.fixture
def rig() -> Rig:
    return Rig()


async def test_reply_to_paused_question_resumes_same_run(rig: Rig) -> None:
    first = await rig.post("research occupancy sensors")
    run_id = first[0]["runId"]
    assert first[-1]["outcome"]["type"] == "interrupt"
    assert first[-1]["outcome"]["interrupts"][0]["id"] == "i1"
    second = await rig.post("US offices")
    assert rig.graph.calls == [f"start:{run_id}", f"resume:{run_id}:US offices"]
    assert second[0]["runId"] == run_id
    assert second[-1]["outcome"]["type"] == "success"


async def test_events_arrive_in_order_with_step_ids(rig: Rig) -> None:
    events = await rig.post("go")
    kinds = [e["type"] for e in events]
    assert kinds[0] == "RUN_STARTED" and kinds[-1] == "RUN_FINISHED"
    assert kinds.index("STATE_SNAPSHOT") < kinds.index("TEXT_MESSAGE_START")
    assert kinds.index("TEXT_MESSAGE_START") < kinds.index("STATE_DELTA")
    deltas = [e for e in events if e["type"] == "STATE_DELTA"]
    assert deltas[0]["delta"][0]["op"] == "add"
    assert deltas[0]["delta"][0]["value"]["step_id"].endswith("-s1")
    assert deltas[1]["delta"][0]["op"] == "replace"
    custom = [e for e in events if e["type"] == "CUSTOM"]
    assert [c["name"] for c in custom] == ["artifact.saved"]


async def test_history_returns_same_steps_as_stream(rig: Rig) -> None:
    events = await rig.post("go")
    run_id = events[0]["runId"]
    await rig.runs.put(
        RunRecord(
            run_id=run_id,
            thread_id="t1",
            user_id=ALICE,
            agent="research",
            status=RunStatus.PAUSED,
            created_at=T0,
            updated_at=T0,
        )
    )
    streamed: dict[str, Any] = {}
    for e in events:
        if e["type"] == "STATE_SNAPSHOT":
            streamed = dict(e["snapshot"]["steps"])
        if e["type"] == "STATE_DELTA":
            for op in e["delta"]:
                streamed[op["path"].rsplit("/", 1)[1]] = op["value"]
    resp = await rig.client.get(f"/runs/{run_id}/history")
    assert resp.status_code == 200
    assert resp.json()["steps"] == streamed


async def test_other_users_thread_and_history_look_missing(rig: Rig) -> None:
    events = await rig.post("go")
    run_id = events[0]["runId"]
    await rig.runs.put(
        RunRecord(
            run_id=run_id,
            thread_id="t1",
            user_id=ALICE,
            agent="research",
            status=RunStatus.PAUSED,
            created_at=T0,
            updated_at=T0,
        )
    )
    rig.user = BOB
    body = {
        "threadId": "t1",
        "runId": "c",
        "state": {},
        "tools": [],
        "context": [],
        "forwardedProps": {},
        "messages": [],
    }
    assert (await rig.client.post("/agui", json=body)).status_code == 404
    assert (await rig.client.get(f"/runs/{run_id}/history")).status_code == 404


async def test_structured_resume_payload_reaches_graph_unchanged(rig: Rig) -> None:
    await rig.post("go")
    payload = {"decision": "approve", "fingerprint": "abc", "edited_args": {"to": "x"}}
    body = {
        "threadId": "t1",
        "runId": "c",
        "state": {},
        "tools": [],
        "context": [],
        "forwardedProps": {},
        "messages": [],
        "resume": [{"interruptId": "i1", "status": "resolved", "payload": payload}],
    }
    resp = await rig.client.post("/agui", json=body, headers={"accept": "text/event-stream"})
    assert resp.status_code == 200
    assert rig.graph.answers == [payload]


async def test_reconnect_without_answer_replays_interrupt_and_runs_nothing(rig: Rig) -> None:
    first = await rig.post("go")
    again = await rig.post("")
    assert rig.graph.calls == [f"start:{first[0]['runId']}"]
    assert again[0]["runId"] == first[0]["runId"]
    assert [e["type"] for e in again] == ["RUN_STARTED", "STATE_SNAPSHOT", "RUN_FINISHED"]
    assert again[-1]["outcome"]["type"] == "interrupt"


class LateWriter(FakeGraph):
    """Writes a step row and an event after its last yielded signal."""

    async def start(
        self, user_id: UUID, thread_id: str, run_id: str, message: str
    ) -> AsyncIterator[GraphSignal]:
        await self._step(user_id, run_id, f"{run_id}-s1", StepStatus.RUNNING)
        yield TextReply(message_id="m1", text="working")
        await self._step(user_id, run_id, f"{run_id}-s1", StepStatus.DONE)
        await self.buffer.emit(
            HarnessEvent(
                kind=EventKind.ARTIFACT_SAVED,
                user_id=user_id,
                run_id=run_id,
                thread_id=thread_id,
                at=T0,
                payload={"artifact_id": "late"},
            )
        )


async def test_writes_after_the_last_signal_still_reach_the_stream(rig: Rig) -> None:
    rig.graph = LateWriter(rig.steps, rig.buffer)
    rig.service._graph = rig.graph  # pyright: ignore[reportPrivateUsage]
    events = await rig.post("go")
    last_delta = [e for e in events if e["type"] == "STATE_DELTA"][-1]
    assert last_delta["delta"][0]["value"]["status"] == "done"
    assert [e["value"]["artifact_id"] for e in events if e["type"] == "CUSTOM"] == ["late"]
    assert events[-1]["type"] == "RUN_FINISHED"
    assert rig.buffer.take(events[0]["runId"]) == []


async def test_new_run_without_a_user_message_is_a_run_error(rig: Rig) -> None:
    events = await rig.post("   ")
    assert [e["type"] for e in events] == ["RUN_STARTED", "STATE_SNAPSHOT", "RUN_ERROR"]
    assert events[-1]["code"] == "EmptyRequest"
    assert rig.graph.calls == []
