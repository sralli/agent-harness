"""Exactly one delivery per approved send, however many times the process dies."""

from __future__ import annotations

from uuid import UUID

from harness.core.approvals.fingerprint import send_key
from harness.core.approvals.models import SendOutcome, SendState
from harness.domain.records import ApprovalRecord, ArtifactRecord, SendRecord
from harness.domain.results import DeliveryRequest
from harness.domain.types import ApprovalStatus, ArtifactStatus, SendStatus, VersionRef
from harness.ports import ApprovalStore, ArtifactStore, Clock, DeliveryPort, SendLedger


class SendOnce:
    """check approval -> check packet current -> write intent -> send with key -> mark sent.

    Every step can be run again after a crash. The ledger refuses a second intent for a key, and
    the firm returns the first receipt for a repeated key, so a rerun never delivers twice.
    """

    def __init__(
        self,
        approvals: ApprovalStore,
        artifacts: ArtifactStore,
        ledger: SendLedger,
        firm: DeliveryPort,
        clock: Clock,
    ) -> None:
        self._approvals = approvals
        self._artifacts = artifacts
        self._ledger = ledger
        self._firm = firm
        self._clock = clock

    async def send(self, user_id: UUID, approval_id: str) -> SendOutcome:
        approval = await self._approvals.get(user_id, approval_id)
        if approval is None or approval.status is not ApprovalStatus.APPROVED:
            return _blocked("no approved request for this send")
        packet = VersionRef(id=approval.packet_id, version=approval.packet_version)
        key = send_key(packet)

        existing = await self._ledger.get(user_id, key)
        if existing is not None:
            settled = _settled(existing, approval.approval_id)
            if settled is not None:
                return settled

        latest = await self._artifacts.get(user_id, packet.id)
        stale = await self._why_not_current(user_id, approval, packet, latest)
        if stale is not None or latest is None:
            return _blocked(stale or f"packet {packet} not found")

        if existing is None:  # a rerun after a crash finds its intent and goes straight on
            now = self._clock.now()
            written = await self._ledger.record_intent(
                SendRecord(
                    send_key=key,
                    user_id=user_id,
                    approval_id=approval.approval_id,
                    packet_ref=packet,
                    status=SendStatus.INTENT,
                    created_at=now,
                    updated_at=now,
                )
            )
            if not written:  # someone else wrote the key since we looked: act on what is there
                current = await self._ledger.get(user_id, key)
                if current is None:
                    return _blocked(f"send {key} could not be recorded")
                settled = _settled(current, approval.approval_id)
                if settled is not None:
                    return settled
        receipt = await self._firm.send(
            DeliveryRequest(
                key=key, recipient=approval.recipient, packet=packet, body=latest.content
            )
        )
        await self._ledger.mark(
            user_id, key, SendStatus.SENT, receipt.delivery_id, self._clock.now()
        )
        return SendOutcome(state=SendState.SENT, send_key=key, delivery_id=receipt.delivery_id)

    async def _why_not_current(
        self,
        user_id: UUID,
        approval: ApprovalRecord,
        packet: VersionRef,
        latest: ArtifactRecord | None,
    ) -> str | None:
        if latest is None:
            return f"packet {packet} not found"
        if latest.version != packet.version:
            return f"packet {packet} is no longer the current version"
        if latest.status is ArtifactStatus.STALE:
            return f"packet {packet} is stale: {latest.stale_reason}"
        for ref in approval.input_versions:
            # A ref the artifact store does not know is a collection version: the change tracker
            # marks the packet itself stale when one of those changes, which is checked above.
            dep = await self._artifacts.get(user_id, ref.id, ref.version)
            if dep is not None and dep.status is ArtifactStatus.STALE:
                return f"input {ref} is stale: {dep.stale_reason}"
        return None


def _settled(row: SendRecord, approval_id: str) -> SendOutcome | None:
    """The outcome a ledger row already decides, or None when this approval may continue it."""
    if row.approval_id != approval_id:
        return _blocked(f"send {row.send_key} is already held by approval {row.approval_id}")
    if row.status is SendStatus.SENT:
        return SendOutcome(state=SendState.SENT, send_key=row.send_key, delivery_id=row.delivery_id)
    if row.status is SendStatus.UNKNOWN:
        return SendOutcome(
            state=SendState.UNKNOWN, send_key=row.send_key, reason="an earlier send is unconfirmed"
        )
    return None


def _blocked(reason: str) -> SendOutcome:
    return SendOutcome(state=SendState.BLOCKED, reason=reason)
