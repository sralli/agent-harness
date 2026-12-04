"""GET /threads/{id}/messages: the whole conversation of a thread, from stored records."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, JsonValue

from harness.api.agui.seams import RootGraph
from harness.api.threads.service import ThreadList, ThreadView
from harness.domain.types import Unknown
from harness.ports import RunStore, TurnStore

RUN_UNKNOWN = Unknown(reason="the run record is not stored")


class UserMessage(BaseModel):
    id: str
    text: str


class TurnView(BaseModel):
    run_id: str
    user: UserMessage
    events: list[dict[str, JsonValue]]  # AG-UI events in wire form, in the order they were sent
    status: str | Unknown  # the run's status


class OpenCard(BaseModel):
    """The open question or approval, in the shape RUN_FINISHED sends it, so the page answers it
    the same way as live."""

    id: str
    reason: str
    message: str | None
    metadata: dict[str, Any]  # Any: card JSON


class ThreadMessages(BaseModel):
    thread: ThreadView
    turns: list[TurnView]
    pending: OpenCard | None  # None: nothing is waiting for the person


class ThreadMessagesReader:
    def __init__(
        self, threads: ThreadList, turns: TurnStore, runs: RunStore, graph: RootGraph
    ) -> None:
        self._threads = threads
        self._turns = turns
        self._runs = runs
        self._graph = graph

    async def read(self, user_id: UUID, thread_id: str) -> ThreadMessages:
        thread = await self._threads.read(user_id, thread_id)  # NotFound for another person's
        stored = await self._turns.list_for_thread(user_id, thread_id)
        runs = {
            r.run_id: r.status.value for r in await self._runs.list_for_thread(user_id, thread_id)
        }
        waiting = await self._graph.pending_interrupt(user_id, thread_id)
        return ThreadMessages(
            thread=thread,
            turns=[
                TurnView(
                    run_id=t.run_id,
                    user=UserMessage(id=t.user_message_id, text=t.user_text),
                    events=t.items,
                    status=runs.get(t.run_id, RUN_UNKNOWN),
                )
                for t in stored
            ],
            pending=None
            if waiting is None
            else OpenCard(
                id=waiting.interrupt_id,
                reason=waiting.reason,
                message=waiting.message,
                metadata={"run_id": waiting.run_id, **waiting.payload},
            ),
        )
