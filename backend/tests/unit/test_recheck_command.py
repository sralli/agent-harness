"""REF12: `/recheck` reruns what a change made stale, from the chat, on the production wiring.

Assertions read stored records and event payloads, never prose.
"""

from __future__ import annotations

from typing import Any

import pytest
from tests.support import ALICE, BOB
from tests.unit.test_chat_endpoint import Chat, Events, answer_gaps, interrupt_of

from harness.api import recheck_command
from harness.core.approvals.fingerprint import send_key
from harness.domain.records import ArtifactRecord
from harness.domain.types import ArtifactStatus, EntityRef, RunStatus, StepStatus, VersionRef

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


async def packet_of(chat: Chat, invention: str, version: int) -> ArtifactRecord:
    """The counsel packet of one invention at one version."""
    (found,) = [
        r
        for r in await chat.stack.artifacts.list_for_user(ALICE)
        if r.kind == "counsel_packet"
        and r.version == version
        and any(isinstance(i, EntityRef) and i.id == invention for i in r.inputs)
    ]
    return found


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
    approval = await answer_gaps(
        chat, thread, interrupt_of(await chat.resume(thread, card, chosen))
    )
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
        assert set(ref) == {"id", "version", "kind", "name"} and isinstance(ref["version"], int)
        assert ref["name"]
    assert {r["kind"] for r in value["rerun"]} == {
        "feature-matrix", "recommendations", "form", "counsel_packet", "document",
    }  # fmt: skip  # the documents built from them are rebuilt too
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
    selection_before = await latest(chat, "selection")
    events = await chat.say(THREAD, "/recheck")
    assert events[0]["type"] == "RUN_STARTED" and events[-1]["outcome"]["type"] == "success"
    run_id = events[0]["runId"]
    run = await chat.stack.runs.get(ALICE, run_id)
    assert run is not None and run.status is RunStatus.DONE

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
    # the person's own selection (INV-1 and INV-4) is not overwritten by a recheck
    assert await latest(chat, "selection") == selection_before
    # the fill step lists the form versions it really saved, and the UI is told the same
    fill = next(s for s in steps if s.step_id.endswith("-fill"))
    forms_now = await latest(chat, "form")
    for ref in fill.outputs:
        assert forms_now[ref.id][0] == ref.version and ref.version == 2
    saved = {
        (e["value"]["artifact_id"], e["value"]["version"])
        for e in named(events, "artifact.saved")
        if e["value"].get("status")
    }
    assert {(r.id, r.version) for r in fill.outputs} <= saved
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
    assert value["still_blocked"][0]["name"] == "Counsel packet · INV-1"
    assert events.index(result) == max(i for i, e in enumerate(events) if e["type"] == "CUSTOM")

    # INV-1 moved to "more evidence first" and counsel has an open question about it: the rebuilt
    # packet is made, but no fresh send is requested (D33 addendum), and the summary says why
    assert events[-1]["outcome"]["type"] == "success"
    assert (
        "No send requested for INV-1: the advice for it is now more evidence first"
        in (value["summary"])
    )
    assert not await chat.stack.approvals.list_pending(ALICE, THREAD)
    v2 = await packet_of(chat, "INV-1", 2)
    assert await chat.stack.approvals.list_for_packet(ALICE, v2.artifact_id, 2) == []
    key_v2 = send_key(VersionRef(id=v2.artifact_id, version=2))
    assert await chat.stack.firm.query(key_v2) is None  # nothing was sent by the recheck
    assert await chat.stack.firm.query(key_v1) is not None  # the v1 delivery stays the only one
    first = await chat.stack.sender.send(ALICE, approval_v1)
    again = await chat.stack.sender.send(ALICE, approval_v1)
    assert first.delivery_id == again.delivery_id  # send-once still holds for v1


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
    assert named(events, "change.result") and events[-1]["outcome"]["type"] == "success"
    await reborn.stack.close()
    again = Chat(database_url)
    await again.stack.open()
    assert await again.stack.graph.pending_interrupt(ALICE, THREAD) is None  # no send: advice
    noop = await again.say(THREAD, "/recheck")  # the rebuilt work is already current
    assert not named(noop, "change.result")
    await again.stack.close()


@pytest.mark.asyncio
async def test_a_crash_after_the_advice_still_reports_the_move_on_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chat = Chat()
    await started(chat)
    await chat.say(THREAD, "apply the change files")

    async def boom(*_: Any, **__: Any) -> None:
        raise RuntimeError("crash after the advice step")

    handoff = chat.stack.graph._handoff  # pyright: ignore[reportPrivateUsage]
    real = handoff.prepare
    monkeypatch.setattr(handoff, "prepare", boom)
    with pytest.raises(RuntimeError):
        await chat.stack.graph._rechecks.recheck(ALICE, THREAD, "run-crash")  # pyright: ignore
    crashed = await chat.stack.runs.get(ALICE, "run-crash")
    assert crashed is not None and crashed.status is RunStatus.FAILED
    advice_now = await latest(chat, "recommendations")
    assert all(s is ArtifactStatus.CURRENT for _, s in advice_now.values())  # redone before crash
    monkeypatch.setattr(handoff, "prepare", real)
    events = await chat.say(THREAD, "/recheck")
    (result,) = named(events, "change.result")
    assert result["value"]["shortlist_changed"] is True  # compared with the pre-change advice
    assert "INV-1 moved" in result["value"]["summary"]
    for kind in ("form", "counsel_packet"):
        assert all(s is ArtifactStatus.CURRENT for _, s in (await latest(chat, kind)).values())


@pytest.mark.asyncio
async def test_a_crash_before_the_ask_leaves_work_the_next_recheck_finishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chat = Chat()
    await started(chat)
    await chat.say(THREAD, "apply the change files")
    monkeypatch.setattr(recheck_command, "send_warranted", lambda *_: None)  # a send is warranted
    service = chat.stack.graph._handoff._approvals  # pyright: ignore[reportPrivateUsage]
    real = service.request_send
    calls = {"n": 0}

    async def once(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("crash after the packet, before the ask")
        return await real(*args, **kwargs)

    monkeypatch.setattr(service, "request_send", once)
    with pytest.raises(RuntimeError):
        await chat.stack.graph._rechecks.recheck(ALICE, THREAD, "run-crash")  # pyright: ignore
    v2 = await packet_of(chat, "INV-1", 2)
    assert v2.status is ArtifactStatus.CURRENT  # the packet is saved, nobody was asked
    assert await chat.stack.approvals.list_for_packet(ALICE, v2.artifact_id, 2) == []
    events = await chat.say(THREAD, "/recheck")  # nothing is stale, but a send is owed
    assert events[-1]["outcome"]["type"] == "interrupt"
    card = events[-1]["outcome"]["interrupts"][0]
    assert card["metadata"]["packet_version"] == 2
    again = await chat.say(THREAD, "/recheck")  # asked now: nothing more to do
    assert not named(again, "change.result")
    assert len(await chat.stack.approvals.list_for_packet(ALICE, v2.artifact_id, 2)) == 1


@pytest.mark.asyncio
async def test_a_rejected_packet_is_not_asked_again_by_a_later_recheck() -> None:
    chat = Chat()
    card = interrupt_of(await chat.say(THREAD, ASK))
    chosen = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    approval = interrupt_of(await chat.resume(THREAD, card, chosen))
    meta = approval["metadata"]
    reject = {"kind": "approval", "interruptId": approval["id"], "approvalId": meta["approval_id"],
              "fingerprint": meta["fingerprint"], "decision": "reject"}  # fmt: skip
    await chat.resume(THREAD, approval, reject)
    noop = await chat.say(THREAD, "/recheck")
    assert not named(noop, "change.result") and not await chat.stack.approvals.list_pending(
        ALICE, THREAD
    )


def test_a_send_is_warranted_only_for_counsel_review_without_an_open_question() -> None:
    questions = ["Counsel: confirm P-5's contribution and ownership of INV-1"]
    assert recheck_command.send_warranted("counsel_review", "INV-4", questions) is None
    assert "more evidence first" in str(
        recheck_command.send_warranted("more_evidence", "INV-1", [])
    )
    assert "lower priority" in str(recheck_command.send_warranted("deprioritise", "INV-1", []))
    assert "open question" in str(
        recheck_command.send_warranted("counsel_review", "INV-1", questions)
    )


@pytest.mark.asyncio
async def test_a_partial_packet_step_still_offers_the_selection_card() -> None:
    chat = Chat()
    first = interrupt_of(await chat.say(THREAD, ASK))
    handoff = chat.stack.graph._handoff  # pyright: ignore[reportPrivateUsage]
    assert await handoff.pending_selection(ALICE, THREAD) is not None
    chosen = {"kind": "answer", "interruptId": first["id"], "answer": {"first": "INV-1"}}
    await chat.resume(THREAD, first, chosen)
    assert await handoff.pending_selection(ALICE, THREAD) is None  # finished
    run = (await chat.stack.runs.list_for_thread(ALICE, THREAD))[0]
    step = next(s for s in await chat.stack.steps.list_for_run(ALICE, run.run_id)
                if s.step_id.endswith("-packet"))  # fmt: skip
    partial = step.model_copy(update={"status": StepStatus.FAILED, "seq": None})
    await chat.stack.steps.append(partial)  # failed part-way, with outputs saved
    assert partial.outputs
    assert await handoff.pending_selection(ALICE, THREAD) is not None
