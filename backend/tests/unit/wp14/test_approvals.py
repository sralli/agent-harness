"""WP14 acceptance tests: exact-action approval and exactly one delivery per approved send."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

import pytest
from tests.support import ALICE, BOB, T0, make_ctx

from harness.adapters.memory import (
    MemoryApprovalStore,
    MemoryArtifactStore,
    MemoryDelivery,
    MemorySendLedger,
)
from harness.core.approvals import (
    ApprovalService,
    Decision,
    SendOnce,
    SendState,
    approval_fingerprint,
)
from harness.domain.errors import ApprovalMismatch, NotFound
from harness.domain.records import ApprovalRecord, ArtifactRecord, SendRecord
from harness.domain.results import DeliveryReceipt, DeliveryRequest
from harness.domain.types import ApprovalStatus, ArtifactStatus, SendStatus, VersionRef

PACKET = VersionRef(id="pkt_1", version=2)
INPUT = VersionRef(id="art_9", version=1)


class FixedClock:
    def now(self) -> datetime:
        return T0


class Ids:
    def __init__(self) -> None:
        self.n = 0

    def new_id(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}_{self.n}"


class Crash(Exception):
    """A simulated process kill."""


class KillableFirm:
    """Wraps the mock firm; can die before dispatch or after the firm commits."""

    def __init__(self) -> None:
        self.firm = MemoryDelivery()
        self.committed: set[str] = set()  # keys the firm has accepted
        self.die_before = False
        self.die_after_commit = False

    async def send(self, request: DeliveryRequest) -> DeliveryReceipt:
        if self.die_before:
            raise Crash("before dispatch")
        receipt = await self.firm.send(request)
        self.committed.add(request.key)
        if self.die_after_commit:
            raise Crash("after the firm committed")
        return receipt

    async def query(self, key: str) -> DeliveryReceipt | None:
        return await self.firm.query(key)


class KillableLedger(MemorySendLedger):
    """Dies when marking sent: the firm has the delivery, the ledger has only the intent."""

    def __init__(self) -> None:
        super().__init__()
        self.die_on_mark = False

    async def mark(
        self,
        user_id: UUID,
        send_key: str,
        status: SendStatus,
        delivery_id: str | None,
        at: datetime,
    ) -> None:
        if self.die_on_mark:
            raise Crash("before acknowledgement")
        await super().mark(user_id, send_key, status, delivery_id, at)


class World:
    def __init__(self) -> None:
        self.approvals = MemoryApprovalStore()
        self.artifacts = MemoryArtifactStore()
        self.ledger = KillableLedger()
        self.firm = KillableFirm()
        self.service = ApprovalService(self.approvals, FixedClock(), Ids())
        self.sender = SendOnce(self.approvals, self.artifacts, self.ledger, self.firm, FixedClock())

    async def packet(
        self, version: int = 2, status: ArtifactStatus = ArtifactStatus.CURRENT
    ) -> None:
        await self.artifacts.save(
            ArtifactRecord(
                artifact_id=PACKET.id,
                version=version,
                kind="counsel_packet",
                user_id=ALICE,
                content=f"packet v{version}",
                content_hash=f"h{version}",
                status=status,
                stale_reason="input changed" if status is ArtifactStatus.STALE else None,
                created_at=T0,
            )
        )

    async def request(self, recipient: str = "counsel@firm.example") -> ApprovalRecord:
        return await self.service.request_send(make_ctx(), recipient, PACKET, [INPUT])

    async def approved(self) -> ApprovalRecord:
        await self.packet()
        req = await self.request()
        return await self.service.decide(ALICE, req.approval_id, req.fingerprint, Decision.APPROVE)


def _deliveries(w: World) -> int:
    return len(w.firm.committed)


async def test_request_pauses_on_the_exact_action() -> None:
    w = World()
    req = await w.request()
    payload = w.service.interrupt_for(req)
    assert req.status is ApprovalStatus.PENDING
    assert payload.action == {
        "tool": "packets.request_send",
        "recipient": "counsel@firm.example",
        "packet": "pkt_1@2",
        "input_versions": ["art_9@1"],
    }
    assert payload.fingerprint == approval_fingerprint(
        ALICE, "research", "packets.request_send", "counsel@firm.example", PACKET, [INPUT]
    )
    assert (await w.sender.send(ALICE, req.approval_id)).state is SendState.BLOCKED
    assert _deliveries(w) == 0  # nothing is sent before approval


async def test_reject_changes_nothing() -> None:
    w = World()
    await w.packet()
    req = await w.request()
    rejected = await w.service.decide(ALICE, req.approval_id, req.fingerprint, Decision.REJECT)
    assert rejected.status is ApprovalStatus.REJECTED
    assert await w.approvals.list_pending(ALICE, None) == []
    assert (await w.sender.send(ALICE, req.approval_id)).state is SendState.BLOCKED
    assert _deliveries(w) == 0
    assert await w.ledger.list_by_status(SendStatus.INTENT) == []
    assert (await w.artifacts.get(ALICE, PACKET.id, 2)).status is ArtifactStatus.CURRENT  # type: ignore[union-attr]


async def test_edited_arguments_need_a_new_approval() -> None:
    w = World()
    await w.packet()
    req = await w.request()
    result = await w.service.edit(ALICE, req.approval_id, req.fingerprint, "other@firm.example")
    assert result.approval.status is ApprovalStatus.CANCELLED
    new = result.replacement
    assert new is not None
    assert new.status is ApprovalStatus.PENDING
    assert new.approval_id != req.approval_id
    assert new.fingerprint != req.fingerprint
    assert new.recipient == "other@firm.example"
    # The old approval cannot send, and the old fingerprint cannot approve the new request.
    assert (await w.sender.send(ALICE, req.approval_id)).state is SendState.BLOCKED
    with pytest.raises(ApprovalMismatch):
        await w.service.decide(ALICE, new.approval_id, req.fingerprint, Decision.APPROVE)
    assert (await w.sender.send(ALICE, new.approval_id)).state is SendState.BLOCKED
    assert _deliveries(w) == 0


async def test_another_user_cannot_decide() -> None:
    w = World()
    req = await w.request()
    with pytest.raises(NotFound):
        await w.service.decide(BOB, req.approval_id, req.fingerprint, Decision.APPROVE)
    again = await w.approvals.get(ALICE, req.approval_id)
    assert again is not None and again.status is ApprovalStatus.PENDING
    bobs = await w.service.request_send(make_ctx(BOB), "counsel@firm.example", PACKET, [INPUT])
    assert bobs.fingerprint != req.fingerprint


async def test_decision_must_quote_the_fingerprint() -> None:
    w = World()
    req = await w.request()
    with pytest.raises(ApprovalMismatch):
        await w.service.decide(ALICE, req.approval_id, "not-the-fingerprint", Decision.APPROVE)


async def test_asking_twice_for_the_same_action_gives_one_pending_request() -> None:
    w = World()
    assert (await w.request()).approval_id == (await w.request()).approval_id


async def test_approved_send_delivers_once_and_repeats_are_harmless() -> None:
    w = World()
    approval = await w.approved()
    first = await w.sender.send(ALICE, approval.approval_id)
    second = await w.sender.send(ALICE, approval.approval_id)
    assert first.state is second.state is SendState.SENT
    assert first.delivery_id == second.delivery_id
    assert _deliveries(w) == 1
    row = await w.ledger.get(ALICE, "pkt_1@2")
    assert row is not None and row.status is SendStatus.SENT and row.delivery_id


async def test_kill_before_dispatch_delivers_exactly_once() -> None:
    w = World()
    approval = await w.approved()
    w.firm.die_before = True
    with pytest.raises(Crash):
        await w.sender.send(ALICE, approval.approval_id)
    assert _deliveries(w) == 0
    assert (await w.ledger.get(ALICE, "pkt_1@2")).status is SendStatus.INTENT  # type: ignore[union-attr]
    w.firm.die_before = False
    assert (await w.sender.send(ALICE, approval.approval_id)).state is SendState.SENT
    assert _deliveries(w) == 1


async def test_kill_after_the_firm_commits_delivers_exactly_once() -> None:
    w = World()
    approval = await w.approved()
    w.firm.die_after_commit = True
    with pytest.raises(Crash):
        await w.sender.send(ALICE, approval.approval_id)
    assert _deliveries(w) == 1
    w.firm.die_after_commit = False
    assert (await w.sender.send(ALICE, approval.approval_id)).state is SendState.SENT
    assert _deliveries(w) == 1


async def test_kill_before_acknowledgement_delivers_exactly_once() -> None:
    w = World()
    approval = await w.approved()
    w.ledger.die_on_mark = True
    with pytest.raises(Crash):
        await w.sender.send(ALICE, approval.approval_id)
    assert _deliveries(w) == 1
    assert (await w.ledger.get(ALICE, "pkt_1@2")).status is SendStatus.INTENT  # type: ignore[union-attr]
    w.ledger.die_on_mark = False
    done = await w.sender.send(ALICE, approval.approval_id)
    assert done.state is SendState.SENT
    assert _deliveries(w) == 1
    assert (await w.ledger.get(ALICE, "pkt_1@2")).status is SendStatus.SENT  # type: ignore[union-attr]


async def test_unknown_send_is_not_retried() -> None:
    w = World()
    approval = await w.approved()
    await w.sender.send(ALICE, approval.approval_id)
    await w.ledger.mark(ALICE, "pkt_1@2", SendStatus.UNKNOWN, None, T0)
    assert (await w.sender.send(ALICE, approval.approval_id)).state is SendState.UNKNOWN
    assert _deliveries(w) == 1


async def test_stale_or_superseded_packet_blocks_the_send() -> None:
    w = World()
    approval = await w.approved()
    await w.artifacts.mark_stale(ALICE, PACKET, "fixture changed")
    out = await w.sender.send(ALICE, approval.approval_id)
    assert out.state is SendState.BLOCKED and out.reason and "stale" in out.reason
    assert _deliveries(w) == 0
    assert await w.ledger.get(ALICE, "pkt_1@2") is None  # no intent was written

    w2 = World()
    approval2 = await w2.approved()
    await w2.packet(version=3)  # a newer version supersedes the approved one
    out2 = await w2.sender.send(ALICE, approval2.approval_id)
    assert out2.state is SendState.BLOCKED and _deliveries(w2) == 0


async def test_stale_packet_cancels_pending_approvals() -> None:
    w = World()
    req = await w.request()
    pkt2 = VersionRef(id="pkt_2", version=1)
    other = await w.service.request_send(make_ctx(), "x@firm.example", pkt2, [])
    assert await w.service.cancel_for_stale_packet(ALICE, PACKET) == [req.approval_id]
    got = await w.approvals.get(ALICE, req.approval_id)
    assert got is not None and got.status is ApprovalStatus.CANCELLED
    kept = await w.approvals.get(ALICE, other.approval_id)
    assert kept is not None and kept.status is ApprovalStatus.PENDING


@pytest.mark.xfail(
    reason="needs ApprovalStore.cancel_for_packet widened to approved, unsent rows (shared port)",
    strict=True,
)
async def test_stale_packet_cancels_an_approved_unsent_approval() -> None:
    w = World()
    approval = await w.approved()
    await w.artifacts.mark_stale(ALICE, PACKET, "fixture changed")
    await w.service.cancel_for_stale_packet(ALICE, PACKET)
    got = await w.approvals.get(ALICE, approval.approval_id)
    assert got is not None and got.status is ApprovalStatus.CANCELLED
    assert (await w.sender.send(ALICE, approval.approval_id)).state is SendState.BLOCKED
    assert _deliveries(w) == 0


async def test_edit_that_changes_nothing_is_refused() -> None:
    w = World()
    req = await w.request()
    with pytest.raises(ApprovalMismatch):
        await w.service.edit(ALICE, req.approval_id, req.fingerprint, req.recipient)
    got = await w.approvals.get(ALICE, req.approval_id)
    assert got is not None and got.status is ApprovalStatus.PENDING


async def test_refused_edit_leaves_no_new_request_on_a_wrong_fingerprint() -> None:
    w = World()
    req = await w.request()
    with pytest.raises(ApprovalMismatch):
        await w.service.edit(ALICE, req.approval_id, "bad", "other@firm.example")
    pending = await w.approvals.list_pending(ALICE, None)
    assert [a.approval_id for a in pending] == [req.approval_id]


async def test_refused_edit_of_a_decided_approval_leaves_no_new_request() -> None:
    w = World()
    req = await w.request()
    await w.service.decide(ALICE, req.approval_id, req.fingerprint, Decision.APPROVE)
    with pytest.raises(ApprovalMismatch):
        await w.service.edit(ALICE, req.approval_id, req.fingerprint, "other@firm.example")
    assert await w.approvals.list_pending(ALICE, None) == []


async def test_second_approval_for_a_sent_packet_is_not_reported_as_delivered() -> None:
    w = World()
    first = await w.approved()
    assert (await w.sender.send(ALICE, first.approval_id)).state is SendState.SENT
    other = await w.request("someone-else@firm.example")
    await w.service.decide(ALICE, other.approval_id, other.fingerprint, Decision.APPROVE)
    out = await w.sender.send(ALICE, other.approval_id)
    assert out.state is SendState.BLOCKED
    assert out.reason and first.approval_id in out.reason
    assert _deliveries(w) == 1


class RacingLedger(KillableLedger):
    """Another worker writes the key between our read and our intent."""

    def __init__(self, rival: SendRecord) -> None:
        super().__init__()
        self.rival = rival
        self.raced = False

    async def get(self, user_id: UUID, send_key: str) -> SendRecord | None:
        row = await super().get(user_id, send_key)
        if not self.raced:
            self.raced = True
            await super().record_intent(self.rival)
        return row


async def test_refused_intent_is_reread_and_an_unknown_send_is_not_retried() -> None:
    w = World()
    approval = await w.approved()
    rival = SendRecord(
        send_key="pkt_1@2",
        user_id=ALICE,
        approval_id=approval.approval_id,
        packet_ref=PACKET,
        status=SendStatus.UNKNOWN,
        created_at=T0,
        updated_at=T0,
    )
    w.ledger = RacingLedger(rival)
    w.sender = SendOnce(w.approvals, w.artifacts, w.ledger, w.firm, FixedClock())
    out = await w.sender.send(ALICE, approval.approval_id)
    assert out.state is SendState.UNKNOWN
    assert _deliveries(w) == 0
    row = await w.ledger.get(ALICE, "pkt_1@2")
    assert row is not None and row.status is SendStatus.UNKNOWN
