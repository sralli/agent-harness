"""Keeps what a run showed in the chat, as the stream sends it, so a reload shows it again.

One recorder per request. It stores the assistant's text (each message as one start, content and
end), the cards (CUSTOM events), a typed answer, and an error, in the order they were sent. What
the run's records already hold (saved outputs, tool calls, steps) is read from them on load, so
those events are not copied. The person's thread title comes from the first message.
"""

from __future__ import annotations

from uuid import UUID

from ag_ui.core import BaseEvent, RunAgentInput
from pydantic import JsonValue

from harness.domain.threads import TurnRecord, title_of
from harness.ports import Clock, ThreadStore, TurnStore

# Events the run's own records already carry (the history endpoint rebuilds them).
RECORDED_ELSEWHERE = frozenset(
    {
        "artifact.saved",
        "artifact.stale",
        "tool.call",
        "code.started",
        "code.finished",
        "code.fallback",
        "subagent.started",
        "subagent.finished",
        "context.compacted",
    }
)


def last_user(request: RunAgentInput) -> tuple[str, str] | None:
    """The newest user message as (id, text), or None when the request carries none."""
    for message in reversed(request.messages):
        if message.role == "user" and isinstance(message.content, str) and message.content.strip():
            return message.id, message.content
    return None


class TurnRecorder:
    def __init__(
        self,
        threads: ThreadStore,
        turns: TurnStore,
        clock: Clock,
        user_id: UUID,
        request: RunAgentInput,
    ) -> None:
        self._threads = threads
        self._turns = turns
        self._clock = clock
        self._user_id = user_id
        self._request = request
        self._turn: TurnRecord | None = None
        self._text: tuple[str, list[str]] | None = None  # the message being written

    async def observe(self, event: BaseEvent) -> None:
        """Take one event the stream is about to send; store what the chat shows again."""
        wire = event.model_dump(mode="json", by_alias=True, exclude_none=True)
        kind = wire["type"]
        if kind == "RUN_STARTED":
            await self._start(wire["runId"])
        elif self._turn is None:
            return
        elif kind == "TEXT_MESSAGE_START":
            self._text = (wire["messageId"], [])
        elif kind == "TEXT_MESSAGE_CONTENT" and self._text is not None:
            self._text[1].append(wire["delta"])
        elif kind == "TEXT_MESSAGE_END":
            await self._end_text()
        elif kind == "CUSTOM" and wire["name"] not in RECORDED_ELSEWHERE:
            await self._add([{"type": "CUSTOM", "name": wire["name"], "value": wire["value"]}])
        elif kind == "RUN_ERROR":
            await self._add([{"type": "RUN_ERROR", "message": wire["message"]}])

    async def close(self) -> None:
        """The stream ended (finished, stopped or the page went away): keep the text so far."""
        if self._turn is not None:
            await self._end_text()
            await self._threads.touch(self._user_id, self._turn.thread_id, self._clock.now())

    async def _start(self, run_id: str) -> None:
        existing = await self._turns.get(self._user_id, run_id)
        message = last_user(self._request)
        if existing is not None:  # an answer or a reload on a run that already has its turn
            self._turn = existing
            if message is not None:  # a typed answer to an open question is a message of its own
                await self._add([{"type": "USER_MESSAGE", "id": message[0], "content": message[1]}])
            return
        if message is None:
            return
        now = self._clock.now()
        self._turn = TurnRecord(
            run_id=run_id,
            thread_id=self._request.thread_id,
            user_id=self._user_id,
            user_message_id=message[0],
            user_text=message[1],
            items=[],
            created_at=now,
            updated_at=now,
        )
        await self._turns.put(self._turn)
        await self._threads.name_if_new(
            self._user_id, self._request.thread_id, title_of(message[1])
        )
        await self._threads.touch(self._user_id, self._request.thread_id, now)

    async def _end_text(self) -> None:
        if self._text is None:
            return
        message_id, parts = self._text
        self._text = None
        text = "".join(parts)
        if text == "":
            return
        await self._add(
            [
                {"type": "TEXT_MESSAGE_START", "messageId": message_id, "role": "assistant"},
                {"type": "TEXT_MESSAGE_CONTENT", "messageId": message_id, "delta": text},
                {"type": "TEXT_MESSAGE_END", "messageId": message_id},
            ]
        )

    async def _add(self, items: list[dict[str, JsonValue]]) -> None:
        assert self._turn is not None
        self._turn = self._turn.model_copy(
            update={"items": [*self._turn.items, *items], "updated_at": self._clock.now()}
        )
        await self._turns.put(self._turn)


class TurnLog:
    """The one thing the AG-UI service holds: it hands out a recorder for each request."""

    def __init__(self, threads: ThreadStore, turns: TurnStore, clock: Clock) -> None:
        self._threads = threads
        self._turns = turns
        self._clock = clock

    def recorder(self, user_id: UUID, request: RunAgentInput) -> TurnRecorder:
        return TurnRecorder(self._threads, self._turns, self._clock, user_id, request)
