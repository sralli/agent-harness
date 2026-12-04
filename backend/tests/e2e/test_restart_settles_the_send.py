"""R11 and R45: a send left in `intent` when the process died is settled at boot, once.

The app keeps the mock counsel firm in Postgres and runs boot recovery in its lifespan, so the
rebuilt process asks the firm by send key and finds the first delivery instead of sending again.
"""

from __future__ import annotations

import uuid
from typing import cast

import pytest
from pydantic import SecretStr
from tests.support import ALICE
from tests.unit.test_chat_endpoint import Chat, interrupt_of

from harness.adapters.counsel.postgres_firm import PostgresCounselFirm
from harness.api.app import create_app
from harness.api.settings import Settings
from harness.core.approvals.fingerprint import send_key
from harness.domain.records import SendRecord
from harness.domain.types import SendStatus, VersionRef

pytestmark = pytest.mark.db
ASK = "Review our patent disclosures: which deserve counsel review?"


async def approve_with_a_lost_reply(chat: Chat, thread: str) -> str:
    """Approve the INV-1 send while the firm loses its reply. Returns the send key."""
    card = interrupt_of(await chat.say(thread, ASK))
    chosen = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    approval = interrupt_of(await chat.resume(thread, card, chosen))
    meta = approval["metadata"]
    cast(PostgresCounselFirm, chat.stack.firm).faults.late_commit = True  # reply lost
    decision = {
        "kind": "approval",
        "interruptId": approval["id"],
        "approvalId": meta["approval_id"],
        "fingerprint": meta["fingerprint"],
        "decision": "approve",
    }
    await chat.resume(thread, approval, decision)
    return send_key(VersionRef(id=meta["packet_id"], version=meta["packet_version"]))


async def test_a_restart_with_a_send_in_intent_settles_it_once(database_url: str) -> None:
    first = Chat(database_url)
    await first.stack.open()
    key = await approve_with_a_lost_reply(first, "t-boot")
    row = await first.stack.ledger.get(ALICE, key)
    assert row is not None and row.status is SendStatus.INTENT  # died between intent and receipt
    firm = cast(PostgresCounselFirm, first.stack.firm)
    assert await firm.stored_count(key) == 1  # the firm did take it
    await first.stack.close()

    reborn = Chat(database_url)  # a new process over the same database
    settings = Settings(jwt_secret=SecretStr(uuid.uuid4().hex * 2), database_url=database_url)
    app = create_app(settings, chat=reborn.stack)
    async with app.router.lifespan_context(app):  # the app's startup runs boot recovery
        settled = await reborn.stack.ledger.get(ALICE, key)
        assert settled is not None and settled.status is SendStatus.SENT
        receipt = await reborn.stack.firm.query(key)
        assert receipt is not None and settled.delivery_id == receipt.delivery_id
        approval_id = settled.approval_id
        again = await reborn.stack.sender.send(ALICE, approval_id)  # asked to send again
        assert again.delivery_id == receipt.delivery_id
    reborn_firm = cast(PostgresCounselFirm, reborn.stack.firm)
    assert await reborn_firm.stored_count(key) == 1  # one delivery, however many sends
    assert await reborn_firm.attempt_count(key) == 1  # and the firm was only asked once


async def test_a_send_the_firm_never_saw_becomes_unknown_not_a_second_attempt(
    database_url: str,
) -> None:
    chat = Chat(database_url)
    await chat.stack.open()
    key = "pkt_never_sent@1"
    now = chat.stack.clock.now()
    await chat.stack.ledger.record_intent(
        SendRecord(
            send_key=key, user_id=ALICE, approval_id="appr-x",
            packet_ref=VersionRef(id="pkt_never_sent", version=1),
            status=SendStatus.INTENT, created_at=now, updated_at=now,
        )
    )  # fmt: skip
    await chat.stack.close()
    reborn = Chat(database_url)
    await reborn.stack.open()  # boot recovery
    row = await reborn.stack.ledger.get(ALICE, key)
    assert row is not None and row.status is SendStatus.UNKNOWN
    assert await reborn.stack.firm.query(key) is None  # recovery asked, it did not send
    await reborn.stack.close()
