"""Approval cards: which one is open, and what an answer to it does."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable
from uuid import UUID

from pydantic import JsonValue

from harness.api.agui.seams import GraphSignal, PendingInterrupt, TextReply
from harness.api.chat_cards import approval_card
from harness.core.approvals import ApprovalService, Decision, SendOnce, SendOutcome, SendState
from harness.domain.errors import HarnessError
from harness.ports import ApprovalStore, IdFactory


class BadAnswer(HarnessError):
    """The person's answer does not fit the open card."""


class ApprovalFlow:
    def __init__(
        self, service: ApprovalService, rows: ApprovalStore, sender: SendOnce, ids: IdFactory
    ) -> None:
        self._service = service
        self._rows = rows
        self._sender = sender
        self._ids = ids

    async def pending(self, user_id: UUID, thread_id: str) -> PendingInterrupt | None:
        """The oldest approval still waiting on this thread, read from the store."""
        waiting = await self._rows.list_pending(user_id, thread_id)
        return approval_card(waiting[0]) if waiting else None

    async def decide(
        self, user_id: UUID, pending: PendingInterrupt, answer: JsonValue
    ) -> AsyncIterator[GraphSignal]:
        """Apply approve, reject or edit. Nothing changes unless the action succeeds."""
        if not isinstance(answer, dict) or answer.get("kind") != "approval":
            raise BadAnswer("use Approve, Reject or Edit on the approval card")
        meta = pending.payload
        approval_id = str(meta["approval_id"])
        fingerprint = answer.get("fingerprint")
        if (
            answer.get("approvalId") != approval_id
            or not isinstance(fingerprint, str)
            or not fingerprint
        ):
            raise BadAnswer("the approval id or fingerprint is missing or does not match")
        match answer.get("decision"):
            case "approve":
                sent = await self.whole(self.approve(user_id, approval_id, fingerprint))
                word = "Sent" if sent.state is SendState.SENT else f"Not sent ({sent.reason})"
                yield self._say(
                    f"{word}: {meta['packet_id']} v{meta['packet_version']}; "
                    f"delivery {sent.delivery_id}."
                )
            case "reject":
                await self.whole(
                    self._service.decide(user_id, approval_id, fingerprint, Decision.REJECT)
                )
                yield self._say("Rejected: nothing was sent.")
            case "edit":
                edited = answer.get("editedArgs")
                recipient = edited.get("recipient") if isinstance(edited, dict) else None
                if not isinstance(recipient, str) or not recipient:
                    raise BadAnswer("an edit needs a recipient")
                await self.whole(self._service.edit(user_id, approval_id, fingerprint, recipient))
                yield self._say(
                    f"Edited: the old request is cancelled; a new one asks {recipient}."
                )
            case _:
                raise BadAnswer("decision must be approve, reject or edit")

    async def approve(self, user_id: UUID, approval_id: str, fingerprint: str) -> SendOutcome:
        """Approve, then send: one unit, so an approval never ends without its send."""
        await self._service.decide(user_id, approval_id, fingerprint, Decision.APPROVE)
        return await self._sender.send(user_id, approval_id)

    @staticmethod
    async def whole[T](work: Awaitable[T]) -> T:
        """Run `work` to its end even when the stream that asked for it is cancelled (Stop or a
        closed page). The caller still sees the cancel afterwards, once the work is done."""
        task = asyncio.ensure_future(work)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if not task.done():
                await asyncio.shield(task)  # a second cancel cannot cut it short either
            raise

    def _say(self, text: str) -> TextReply:
        return TextReply(message_id=self._ids.new_id("msg"), text=text)
