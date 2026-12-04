"""Request, decide and cancel approvals. Nothing here sends anything."""

from __future__ import annotations

from uuid import UUID

from harness.core.approvals.fingerprint import approval_fingerprint
from harness.core.approvals.models import ApprovalInterrupt, Decision, DecisionResult
from harness.domain.context import StepContext
from harness.domain.errors import ApprovalMismatch, NotFound
from harness.domain.records import ApprovalRecord
from harness.domain.types import ApprovalStatus, VersionRef
from harness.ports import ApprovalStore, Clock, IdFactory

SEND_TOOL = "packets.request_send"


class ApprovalService:
    def __init__(self, store: ApprovalStore, clock: Clock, ids: IdFactory) -> None:
        self._store = store
        self._clock = clock
        self._ids = ids

    async def request_send(
        self,
        ctx: StepContext,
        recipient: str,
        packet: VersionRef,
        input_versions: list[VersionRef],
    ) -> ApprovalRecord:
        """Create a pending approval. Asking again for the same exact action returns it."""
        fingerprint = approval_fingerprint(
            ctx.user_id, ctx.agent, SEND_TOOL, recipient, packet, input_versions
        )
        for pending in await self._store.list_pending(ctx.user_id, ctx.thread_id):
            if pending.fingerprint == fingerprint:
                return pending
        record = ApprovalRecord(
            approval_id=self._ids.new_id("apr"),
            user_id=ctx.user_id,
            run_id=ctx.run_id,
            thread_id=ctx.thread_id,
            step_id=ctx.step_id,
            agent=ctx.agent,
            tool=SEND_TOOL,
            recipient=recipient,
            packet_id=packet.id,
            packet_version=packet.version,
            input_versions=input_versions,
            action={
                "tool": SEND_TOOL,
                "recipient": recipient,
                "packet": str(packet),
                "input_versions": [str(v) for v in input_versions],
            },
            fingerprint=fingerprint,
            requested_at=self._clock.now(),
        )
        await self._store.put(record)
        return record

    @staticmethod
    def interrupt_for(record: ApprovalRecord) -> ApprovalInterrupt:
        """What the run pauses on: the exact action, with the fingerprint a decision must quote."""
        return ApprovalInterrupt(
            approval_id=record.approval_id, fingerprint=record.fingerprint, action=record.action
        )

    async def get(self, user_id: UUID, approval_id: str) -> ApprovalRecord | None:
        return await self._store.get(user_id, approval_id)

    async def decide(
        self, user_id: UUID, approval_id: str, fingerprint: str, decision: Decision
    ) -> ApprovalRecord:
        """Only the owner can decide (reads filter by user). A wrong fingerprint raises.

        approve marks it approved. reject only records the rejection.
        """
        if await self._store.get(user_id, approval_id) is None:
            raise NotFound(f"approval {approval_id}")
        approve = decision is Decision.APPROVE
        status = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
        return await self._store.decide(
            user_id, approval_id, fingerprint, status, str(user_id), self._clock.now(), None
        )

    async def edit(
        self, user_id: UUID, approval_id: str, fingerprint: str, recipient: str
    ) -> DecisionResult:
        """Issue a new pending request for the edited action, then cancel the edited one.

        The new request comes first, so a failure in between leaves two pending requests (neither
        can send without a decision) rather than none.
        """
        row = await self._store.get(user_id, approval_id)
        if row is None:
            raise NotFound(f"approval {approval_id}")
        if row.fingerprint != fingerprint or row.status is not ApprovalStatus.PENDING:
            raise ApprovalMismatch("wrong fingerprint or the approval is already decided")
        if recipient == row.recipient:
            raise ApprovalMismatch("the edit changes nothing; approve or reject instead")
        replacement = await self.request_send(
            _context_of(row),
            recipient,
            VersionRef(id=row.packet_id, version=row.packet_version),
            row.input_versions,
        )
        cancelled = await self._store.decide(
            user_id,
            approval_id,
            fingerprint,
            ApprovalStatus.CANCELLED,
            str(user_id),
            self._clock.now(),
            {"recipient": recipient},
        )
        return DecisionResult(approval=cancelled, replacement=replacement)

    async def cancel(self, user_id: UUID, approval_id: str) -> None:
        """Cancel an approval that is still pending, such as one a rejected attempt raised."""
        row = await self._store.get(user_id, approval_id)
        if row is None or row.status is not ApprovalStatus.PENDING:
            return
        await self._store.decide(
            user_id,
            approval_id,
            row.fingerprint,
            ApprovalStatus.CANCELLED,
            "harness",
            self._clock.now(),
            None,
        )

    async def cancel_for_stale_packet(self, user_id: UUID, packet: VersionRef) -> list[str]:
        """The change tracker marked this packet stale: pending approvals on it are cancelled."""
        return await self._store.cancel_for_packet(user_id, packet.id, packet.version)


def _context_of(row: ApprovalRecord) -> StepContext:
    return StepContext(
        user_id=row.user_id,
        run_id=row.run_id,
        thread_id=row.thread_id,
        step_id=row.step_id,
        agent=row.agent,
        phase="handoff",
    )
