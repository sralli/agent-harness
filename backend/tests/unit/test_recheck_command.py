"""REF12: `/recheck` reruns what a change made stale, from the chat, on the production wiring.

Assertions read stored records and event payloads, never prose.
"""

from __future__ import annotations

from typing import Any

import pytest
from tests.support import ALICE, BOB
from tests.unit.test_chat_endpoint import Chat, Events, interrupt_of

from harness.core.approvals.fingerprint import send_key
from harness.domain.types import ApprovalStatus, ArtifactStatus, StepStatus, VersionRef

THREAD = "t-re"
ASK = "Review our patent disclosures: which deserve counsel review?"


def named(events: Events, name: str) -> list[dict[str, Any]]:
    return [e for e in events if e.get("name") == name]


async def latest(chat: Chat, kind: str) -> dict[str, tuple[int, ArtifactStatus]]:
    """artifact id -> (latest version, its status) for one kind."""
    out: dict[str, tuple[int, ArtifactStatus]] = {}
    for row in await chat.stack.artifacts.list_for_user(ALICE):
        if row.kind == kind and row.version >= out.get(row.artifact_id, (0,))[0]:
            out[row.artifact_id] = (row.version, row.status)
    return out


async def approve(chat: Chat, thread: str, approval: dict[str, Any]) -> tuple[str, str]:
    """Approve and send what an approval card asks; returns (approval id, send key)."""
    meta = approval["metadata"]
    decision = {
        "kind": "approval",
        "interruptId": approval["id"],
        "approvalId": meta["approval_id"],
        "fingerprint": meta["fingerprint"],
        "decision": "approve",
    }
    await chat.resume(thread, approval, decision)
    row = await chat.stack.approvals.get(ALICE, meta["approval_id"])
    assert row is not None
    return row.approval_id, send_key(VersionRef(id=row.packet_id, version=row.packet_version))


async def started(chat: Chat, thread: str = THREAD, sent_v1: bool = False) -> tuple[str, str]:
    """INV-1 and INV-4 selected on one thread; INV-1's packet approved and sent when asked.
    Returns (approval id, send key) of that first send, or empty strings."""
    card = interrupt_of(await chat.say(thread, ASK))
    chosen = {
        "kind": "answer",
        "interruptId": card["id"],
        "answer": {"first": "INV-1", "second": "INV-4"},
    }
    approval = interrupt_of(await chat.resume(thread, card, chosen))
    return await approve(chat, thread, approval) if sent_v1 else ("", "")


@pytest.mark.asyncio
async def test_changes_emits_a_summary_and_leaves_the_recheck_to_the_person() -> None:
    chat = Chat()
    await started(chat)
    pending = await chat.stack.graph.pending_interrupt(ALICE, THREAD)
    assert pending is not None
    events = await chat.say(THREAD, "/changes")
    (summary,) = named(events, "change.summary")
    value = summary["value"]
    assert set(value) == {
        "changes", "rerun", "blocked", "kept", "approvals_cancelled",
        "counsel_questions", "recheck_available",
    }  # fmt: skip
    assert [c["id"] for c in value["changes"]] == ["CH-1", "CH-2"]
    assert all(c["title"] for c in value["changes"])
    assert value["recheck_available"] is True
    for ref in [*value["rerun"], *value["blocked"], *value["kept"], *value["approvals_cancelled"]]:
        assert set(ref) == {"id", "version", "kind"} and isinstance(ref["version"], int)
    assert {r["kind"] for r in value["rerun"]} == {
        "feature-matrix", "recommendations", "form", "counsel_packet",
    }  # fmt: skip
    assert value["blocked"]  # the contributor question holds the INV-1 work for a person
    kept = {r["kind"] for r in value["kept"]}
    assert {"form", "counsel_packet", "invention-record-inv-4"} <= kept  # INV-4 stays current
    assert not {r["id"] for r in value["kept"]} & {r["id"] for r in value["rerun"]}
    assert [r["id"] for r in value["approvals_cancelled"]] == [pending.payload["approval_id"]]
    assert value["counsel_questions"] and "P-5" in value["counsel_questions"][0]
    # /changes stops at mark and block: nothing was rebuilt, and no run of the patent agent started
    assert all(v == 1 for v, _ in (await latest(chat, "counsel_packet")).values())
    runs = await chat.stack.runs.list_for_thread(ALICE, THREAD)
    assert not [r for r in runs if r.run_id == events[0]["runId"] and r.agent == "patent"]
    assert not named(events, "change.result")


@pytest.mark.asyncio
async def test_recheck_reruns_only_the_affected_work_and_asks_again() -> None:
    chat = Chat()
    approval_v1, key_v1 = await started(chat, sent_v1=True)
    inv4_before = {k: await latest(chat, k) for k in ("form", "counsel_packet", "field-validation")}
    summary = named(await chat.say(THREAD, "apply the change files"), "change.summary")[0]
    stale_ids = {r["id"] for r in summary["value"]["rerun"]}
    events = await chat.say(THREAD, "/recheck")
    assert events[0]["type"] == "RUN_STARTED" and events[-1]["outcome"]["type"] == "interrupt"
    run_id = events[0]["runId"]

    # the run streams like any run: tool calls, saved artifacts and a step delta
    streamed = {e.get("name") for e in events if e["type"] == "CUSTOM"}
    assert {"code.started", "artifact.saved", "code.finished"} <= streamed
    assert any(e["type"] == "STATE_DELTA" for e in events)
    steps = await chat.stack.steps.list_for_run(ALICE, run_id)
    assert steps and all(s.status is StepStatus.DONE for s in steps)

    # every stale thing has a newer current version; nothing else got a new version
    for kind in ("form", "counsel_packet"):
        now = await latest(chat, kind)
        for art_id, (version, status) in now.items():
            assert status is ArtifactStatus.CURRENT
            was = inv4_before[kind][art_id][0]
            assert version == (was + 1 if art_id in stale_ids else was)
    assert (await latest(chat, "field-validation")) == inv4_before["field-validation"]
    assert all(
        s is ArtifactStatus.CURRENT for _, s in (await latest(chat, "recommendations")).values()
    )
    assert not [  # the INV-4 invention record and the research-side outputs are untouched
        r for r in await chat.stack.artifacts.list_for_user(ALICE)
        if r.version > 1 and r.kind in {"invention-record-inv-4", "prior-art-families"}
    ]  # fmt: skip

    # change.result carries the evidence and what still waits
    (result,) = named(events, "change.result")
    value = result["value"]
    assert set(value) == {"summary", "shortlist_changed", "still_blocked"}
    assert value["shortlist_changed"] is True and "INV-1" in value["summary"]
    assert "P-5" in value["summary"]  # counsel must answer the contributor question
    assert [(r["kind"], r["version"]) for r in value["still_blocked"]] == [("counsel_packet", 2)]
    assert events.index(result) == max(i for i, e in enumerate(events) if e["type"] == "CUSTOM")

    # a fresh approval for the rebuilt packet, through the normal approval path
    card = events[-1]["outcome"]["interrupts"][0]
    assert card["reason"] == "approval" and card["metadata"]["packet_version"] == 2
    row = await chat.stack.approvals.get(ALICE, card["metadata"]["approval_id"])
    assert row is not None and row.status is ApprovalStatus.PENDING
    # nothing was sent by the recheck; the v1 delivery stays the only one
    key_v2 = send_key(VersionRef(id=row.packet_id, version=2))
    assert await chat.stack.firm.query(key_v2) is None
    assert await chat.stack.firm.query(key_v1) is not None
    first = await chat.stack.sender.send(ALICE, approval_v1)
    again = await chat.stack.sender.send(ALICE, approval_v1)
    assert first.delivery_id == again.delivery_id  # send-once still holds for v1
    _, sent_v2 = await approve(chat, THREAD, card)
    assert sent_v2 == key_v2 and await chat.stack.firm.query(key_v2) is not None


@pytest.mark.asyncio
async def test_a_second_recheck_with_nothing_stale_changes_nothing() -> None:
    chat = Chat()
    await started(chat)
    await chat.say(THREAD, "apply the change files")
    await chat.say(THREAD, "recheck affected work")
    before = await chat.stack.artifacts.list_for_user(ALICE)
    events = await chat.say(THREAD, "/recheck")
    assert not named(events, "change.result") and not named(events, "code.started")
    text = "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")
    assert "nothing to rerun" in text
    assert len(await chat.stack.artifacts.list_for_user(ALICE)) == len(before)
    # and a /recheck before any change is the same no-op
    fresh = await chat.say("t-never", "/recheck")
    assert not named(fresh, "change.result") and fresh[-1]["outcome"]["type"] == "success"


@pytest.mark.asyncio
async def test_recheck_never_touches_another_users_thread() -> None:
    chat = Chat()
    await started(chat)
    await chat.say(THREAD, "apply the change files")
    stale_before = [
        (a.artifact_id, a.version) for a in await chat.stack.artifacts.list_for_user(ALICE)
        if a.status is ArtifactStatus.STALE
    ]  # fmt: skip
    assert stale_before
    chat.user = BOB
    # Bob cannot reach Alice's thread at all (same answer as a missing thread)
    probe = await chat.http.post(
        "/agui",
        json={"threadId": THREAD, "runId": "c", "state": {}, "tools": [], "context": [],
              "forwardedProps": {},
              "messages": [{"id": "u", "role": "user", "content": "/recheck"}]},
        headers={"accept": "text/event-stream"},
    )  # fmt: skip
    assert probe.status_code in {403, 404} or "RUN_ERROR" in probe.text
    # on a thread of his own, a /recheck is a no-op and Alice's work is still waiting
    own = await chat.say("t-bob", "/recheck")
    assert not named(own, "change.result")
    chat.user = ALICE
    rows = await chat.stack.artifacts.list_for_user(ALICE)
    assert stale_before == [
        (a.artifact_id, a.version) for a in rows if a.status is ArtifactStatus.STALE
    ]
    assert not [a for a in await chat.stack.artifacts.list_for_user(BOB)]


@pytest.mark.asyncio
async def test_changes_summary_for_a_user_without_dependent_work_is_empty() -> None:
    chat = Chat()
    events = await chat.say("t-empty", "/changes")
    (summary,) = named(events, "change.summary")
    value = summary["value"]
    assert value["recheck_available"] is False
    assert value["rerun"] == value["blocked"] == value["approvals_cancelled"] == []
    assert value["counsel_questions"] == []


@pytest.mark.db
@pytest.mark.asyncio
async def test_recheck_on_postgres_survives_a_restart(database_url: str) -> None:
    first = Chat(database_url)
    await first.stack.open()
    await started(first)
    await first.say(THREAD, "apply the change files")
    await first.stack.close()
    reborn = Chat(database_url)  # a new process over the same database
    await reborn.stack.open()
    events = await reborn.say(THREAD, "/recheck")
    assert named(events, "change.result") and events[-1]["outcome"]["type"] == "interrupt"
    await reborn.stack.close()
    again = Chat(database_url)
    await again.stack.open()
    waiting = await again.stack.graph.pending_interrupt(ALICE, THREAD)
    assert waiting is not None and waiting.payload["packet_version"] == 2
    noop = await again.say(THREAD, "/recheck")  # the rebuilt work is already current
    assert not named(noop, "change.result")
    await again.stack.close()
