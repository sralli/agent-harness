"""What the AG-UI endpoint needs from other packages, as small Protocols.

WP01 (login) and WP12/WP13 (root graph, router) are not in main yet. The endpoint is written
against these seams; wiring binds the real ones when those packages land.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, JsonValue


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class PendingInterrupt(Frozen):
    """A paused run waiting for a person (question card or approval card)."""

    run_id: str
    interrupt_id: str
    reason: Literal["question", "approval"]
    message: str | None = None
    payload: dict[str, Any] = {}  # Any: card JSON


class TextReply(Frozen):
    message_id: str
    text: str


class TextStream(Frozen):
    """A reply written as it is sent: the stream cuts `text` into small chunks, one event each."""

    message_id: str
    text: str


class AskInterrupt(Frozen):
    """The graph paused. Becomes RUN_FINISHED with an interrupt outcome."""

    interrupt: PendingInterrupt


class CustomSignal(Frozen):
    name: str
    value: dict[str, Any]  # Any: event JSON


type GraphSignal = TextReply | TextStream | AskInterrupt | CustomSignal


class RootGraph(Protocol):
    """The root graph wrapped for AG-UI (WP12). Router lives behind `start` (WP13)."""

    async def pending_interrupt(self, user_id: UUID, thread_id: str) -> PendingInterrupt | None: ...

    def resume(
        self, user_id: UUID, pending: PendingInterrupt, answer: JsonValue
    ) -> AsyncIterator[GraphSignal]:
        """Continue the paused run with its own run_id and step. `answer` is the resume payload
        as sent (text, or a structured decision such as an approval), never flattened."""
        ...

    def start(
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        message: str,
        history: list[dict[str, str]] | None = None,
    ) -> AsyncIterator[GraphSignal]:
        """New run: hand to the router. `history`: earlier turns the client sent, oldest first."""
        ...


class ThreadOwnership(Protocol):
    async def claim(self, user_id: UUID, thread_id: str) -> bool:
        """Register the thread for this user if new. False when another user owns it."""
        ...
