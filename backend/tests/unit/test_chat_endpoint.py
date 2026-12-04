"""REF1: one Research run and one Patent run through POST /agui on the real parent loop.

The login is replaced by a fixed user; everything behind it is the production wiring on the fake
model. Assertions read stored records (steps, artifacts, approvals, deliveries), never prose.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from tests.support import ALICE, BOB

from harness.api.agui import AguiService, build_router
from harness.api.owners import MemoryThreadOwners
from harness.api.wiring import ChatStack, build_chat
from harness.core.approvals.fingerprint import send_key
from harness.domain.types import ApprovalStatus, ArtifactStatus, StepStatus, VersionRef

type Events = list[dict[str, Any]]  # Any: AG-UI event JSON


class Chat:
    def __init__(self, database_url: str | None = None, fixtures: Path | None = None) -> None:
        self.user = ALICE
        self.stack: ChatStack = build_chat("fake", {}, database_url, fixtures)
        service = AguiService(
            self.stack.graph, self.stack.steps, MemoryThreadOwners(), self.stack.buffer,
            self.stack.ids, self.stack.artifacts,
        )  # fmt: skip
        self.app = app = FastAPI()
        app.include_router(
            build_router(
                service, self.stack.steps, self.stack.runs, self.stack.tool_calls,
                self.stack.artifacts, lambda: self.user, self.stack.model_mode,
                self.stack.capabilities,
            )
        )  # fmt: skip
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")

    async def post(self, thread: str, **body: Any) -> Events:  # Any: request body parts
        full = {"threadId": thread, "runId": "client", "state": {}, "tools": [], "context": [],
                "forwardedProps": {}, "messages": [], **body}  # fmt: skip
        resp = await self.http.post("/agui", json=full, headers={"accept": "text/event-stream"})
        assert resp.status_code == 200
        return [json.loads(x[6:]) for x in resp.text.splitlines() if x.startswith("data: ")]

    async def say(self, thread: str, text: str) -> Events:
        return await self.post(thread, messages=[{"id": "u", "role": "user", "content": text}])

    async def resume(
        self, thread: str, interrupt: dict[str, Any], payload: dict[str, Any] | str
    ) -> Events:
        entry = {"interruptId": interrupt["id"], "status": "resolved", "payload": payload}
        return await self.post(thread, resume=[entry])


def interrupt_of(events: Events) -> dict[str, Any]:
    done = events[-1]
    assert done["type"] == "RUN_FINISHED" and done["outcome"]["type"] == "interrupt"
    return done["outcome"]["interrupts"][0]


@pytest.mark.asyncio
async def test_research_run_streams_steps_and_a_competitor_table() -> None:
    chat = Chat()
    events = await chat.say("t-r", "Research who already solves room occupancy sensing.")
    kinds = [e["type"] for e in events]
    assert kinds[0] == "RUN_STARTED" and kinds[-1] == "RUN_FINISHED"
    assert "STATE_DELTA" in kinds
    table = next(e for e in events if e.get("name") == "table.competitors")
    assert {r["key"] for r in table["value"]["rows"]} >= {"Veltrix Sensing"}
    run_id = events[0]["runId"]
    steps = await chat.stack.steps.list_for_run(ALICE, run_id)
    assert {s.agent for s in steps} == {"research"}
    assert any(s.skill and s.skill.startswith("find-competitors") for s in steps)
    saved = {a.kind for a in await chat.stack.artifacts.list_for_user(ALICE)}
    assert {"company-list", "page-check"} <= saved
    text = "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")
    assert text == "Research finished. The report is below."
    assert any(e.get("name") == "report.ready" for e in events)


@pytest.mark.asyncio
async def test_patent_run_select_then_approve_sends_once() -> None:
    await patent_story(Chat())


@pytest.mark.db
@pytest.mark.asyncio
async def test_patent_run_on_postgres_survives_a_new_process(database_url: str) -> None:
    """Approvals and the open selection are read from Postgres, so a rebuilt stack sees them."""
    first = Chat(database_url)
    await first.stack.open()  # the Postgres checkpoint saver
    events = await first.say("t-pg", "Review our patent disclosures: which deserve counsel review?")
    card = interrupt_of(events)
    await first.stack.close()
    reborn = Chat(database_url)  # a restart: new stores objects over the same database
    await reborn.stack.open()
    assert await reborn.stack.graph.pending_interrupt(ALICE, "t-pg") is not None
    chosen = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    approval = interrupt_of(await reborn.resume("t-pg", card, chosen))
    await reborn.stack.close()
    again = Chat(database_url)
    await again.stack.open()
    waiting = await again.stack.graph.pending_interrupt(ALICE, "t-pg")
    meta = approval["metadata"]
    assert waiting is not None and waiting.payload["approval_id"] == meta["approval_id"]
    decision = {
        "kind": "approval",
        "interruptId": approval["id"],
        "approvalId": meta["approval_id"],
        "fingerprint": meta["fingerprint"],
        "decision": "approve",
    }
    await again.resume("t-pg", approval, decision)  # a third process finishes the work
    done = await again.stack.approvals.get(ALICE, meta["approval_id"])
    assert done is not None and done.status is ApprovalStatus.APPROVED
    await again.stack.close()


@pytest.mark.asyncio
async def test_a_failed_handoff_step_brings_the_selection_card_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chat = Chat()
    first = await chat.say("t-f", "Review our patent disclosures: which deserve counsel review?")
    card = interrupt_of(first)
    handoff = chat.stack.graph._handoff  # pyright: ignore[reportPrivateUsage]
    real = handoff._code.run  # pyright: ignore[reportPrivateUsage]
    calls = {"n": 0}

    async def flaky(
        state: Any, ctx: Any, base: Any, skill: Any, glue: Any, params: Any = None
    ) -> Any:  # noqa: ANN401, E501  # Any: wraps CodeStep.run
        if skill == "validate-fields" and calls["n"] == 0:
            calls["n"] += 1
            failed = base.model_copy(update={"status": StepStatus.FAILED, "blocker": "boom"})
            return failed, {}
        return await real(state, ctx, base, skill, glue, params)

    monkeypatch.setattr(handoff._code, "run", flaky)  # pyright: ignore[reportPrivateUsage]
    chosen = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    failed = await chat.resume("t-f", card, chosen)
    assert failed[-1]["type"] == "RUN_ERROR"
    back = await chat.stack.graph.pending_interrupt(ALICE, "t-f")
    assert back is not None and back.interrupt_id == card["id"]  # the card is open again
    retried = await chat.resume("t-f", card, chosen)
    assert interrupt_of(retried)["reason"] == "approval"


async def answer_gaps(chat: Chat, thread: str, card: dict[str, Any]) -> dict[str, Any]:
    """Answer each question about a missing note detail (INV-4 has two); return the next card."""
    while card["id"].startswith("ask-") and "-gap-" in card["id"]:
        reply = {"kind": "answer", "interruptId": card["id"], "answer": {"answer": "see inventor"}}
        card = interrupt_of(await chat.resume(thread, card, reply))
    return card


async def patent_story(chat: Chat) -> None:
    first = await chat.say("t-p", "Review our patent disclosures: which deserve counsel review?")
    run_id = first[0]["runId"]
    card = interrupt_of(first)
    assert card["reason"] == "question"
    props = card["metadata"]["response_schema"]["properties"]
    assert {"INV-1", "INV-4"} <= set(props["first"]["enum"])

    chosen = {
        "kind": "answer",
        "interruptId": card["id"],
        "answer": {"first": "INV-1", "second": "INV-4"},
    }
    second = await chat.resume("t-p", card, chosen)
    assert second[0]["runId"] == run_id  # the paused run, not a new one
    asked = interrupt_of(second)  # INV-4's note leaves out its step rule: asked before forms
    assert asked["reason"] == "question" and "INV-4" in asked["message"]
    approval = await answer_gaps(chat, "t-p", asked)
    assert approval["reason"] == "approval"
    meta = approval["metadata"]
    assert meta["tool"] == "packets.request_send" and meta["recipient"] == "counsel"
    pending = await chat.stack.approvals.get(ALICE, meta["approval_id"])
    assert pending is not None and pending.status is ApprovalStatus.PENDING

    decision = {
        "kind": "approval",
        "interruptId": approval["id"],
        "approvalId": meta["approval_id"],
        "fingerprint": meta["fingerprint"],
        "decision": "approve",
    }
    third = await chat.resume("t-p", approval, decision)
    assert third[-1]["outcome"]["type"] == "success"
    done = await chat.stack.approvals.get(ALICE, meta["approval_id"])
    assert done is not None and done.status is ApprovalStatus.APPROVED
    packet = VersionRef(id=done.packet_id, version=done.packet_version)
    receipt = await chat.stack.firm.query(send_key(packet))
    assert receipt is not None  # delivered
    again = await chat.stack.sender.send(ALICE, meta["approval_id"])
    assert again.delivery_id == receipt.delivery_id  # a second send is the same delivery
    assert done.input_versions  # the approval binds to the packet's inputs
    steps = await chat.stack.steps.list_for_run(ALICE, run_id)
    assert {"select", "prepare", "packet"} <= {s.phase for s in steps}
    assert all(s.status is not StepStatus.FAILED for s in steps if s.phase in {"prepare", "packet"})
    kinds = {a.kind: a.status for a in await chat.stack.artifacts.list_for_user(ALICE)}
    assert kinds["selection"] is ArtifactStatus.CURRENT
    assert "counsel_packet" in kinds


@pytest.mark.asyncio
async def test_research_in_the_app_completes_every_phase() -> None:
    """REF5: the profile's call limit lets Research reach voice of customer and publish."""
    chat = Chat()
    events = await chat.say("t-full", "Research who already solves room occupancy sensing.")
    run = await chat.stack.runs.get(ALICE, events[0]["runId"])
    assert run is not None and run.status == "done"
    kinds = {a.kind for a in await chat.stack.artifacts.list_for_user(ALICE)}
    assert "competitor-matrix" in kinds


@pytest.mark.asyncio
async def test_change_command_marks_stale_cancels_approval_and_blocks() -> None:
    """REF5: the app applies CH-1 and CH-2 and reacts as `make demo` prints."""
    chat = Chat()
    other = await chat.say("t-other", "Review our patent disclosures: which deserve review?")
    other_card = interrupt_of(other)
    await chat.resume("t-other", other_card, {"kind": "answer", "answer": {"first": "INV-4"}})
    events = await chat.say("t-ch", "Review our patent disclosures: which deserve counsel review?")
    card = interrupt_of(events)
    chosen = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    approval = interrupt_of(await chat.resume("t-ch", card, chosen))
    approval_id = approval["metadata"]["approval_id"]
    before = await chat.stack.artifacts.list_for_user(ALICE)
    assert all(a.status is ArtifactStatus.CURRENT for a in before)

    changed = await chat.say("t-ch", "apply the change files")
    stale = [e for e in changed if e.get("name") == "artifact.stale"]
    assert stale and all(e["value"]["mode"] == "fake" for e in stale)
    assert {"artifact_id", "version", "reason"} <= stale[0]["value"].keys()
    rows = await chat.stack.artifacts.list_for_user(ALICE)
    stale_rows = [a for a in rows if a.status is ArtifactStatus.STALE]
    assert {a.kind for a in stale_rows} >= {"counsel_packet", "form"}
    cancelled = await chat.stack.approvals.get(ALICE, approval_id)
    assert cancelled is not None and cancelled.status is ApprovalStatus.CANCELLED
    assert any(a.kind == "counsel-questions" for a in rows)
    runs = await chat.stack.runs.list_for_thread(ALICE, "t-ch")
    blocked = [
        s for r in runs for s in await chat.stack.steps.list_for_run(ALICE, r.run_id)
        if s.status is StepStatus.BLOCKED
    ]  # fmt: skip
    assert blocked
    # INV-4 lives in another thread and does not depend on the changed facts: it stays current
    inv4 = [a for a in rows if any(getattr(i, "id", "") == "INV-4" for i in a.inputs)]
    assert inv4 and all(a.status is ArtifactStatus.CURRENT for a in inv4 if a.kind == "form")
    # a command in a thread with nothing open gets a run of its own, holding no steps
    again = await chat.say("t-fresh", "apply the change files")
    assert not [e for e in again if e.get("name") == "artifact.stale"]
    run_id = again[0]["runId"]
    assert await chat.stack.steps.list_for_run(ALICE, run_id) == []
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=chat.app), base_url="http://t")
    history = (await http.get(f"/runs/{run_id}/history")).json()
    assert history["steps"] == {} and history["mode"] == "fake"


@pytest.mark.asyncio
async def test_run_history_reports_the_model_mode() -> None:
    chat = Chat()
    app = FastAPI()
    app.include_router(
        build_router(
            AguiService(chat.stack.graph, chat.stack.steps, MemoryThreadOwners(),
                        chat.stack.buffer, chat.stack.ids, chat.stack.artifacts),
            chat.stack.steps, chat.stack.runs, chat.stack.tool_calls, chat.stack.artifacts,
            lambda: ALICE, chat.stack.model_mode,
        )
    )  # fmt: skip
    events = await chat.say("t-m", "Research who already solves room occupancy sensing.")
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    body = (await http.get(f"/runs/{events[0]['runId']}/history")).json()
    assert body["mode"] == "fake"


@pytest.mark.asyncio
async def test_change_by_one_user_marks_the_other_stale_without_leaking() -> None:
    chat = Chat()
    chat.user = BOB
    card = interrupt_of(
        await chat.say("t-b", "Review our patent disclosures: which deserve review?")
    )
    await chat.resume(
        "t-b", card, {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    )
    bob_ids = {a.artifact_id for a in await chat.stack.artifacts.list_for_user(BOB)}
    chat.user = ALICE
    events = await chat.say("t-a", "apply the change files")
    text = json.dumps(events)
    assert not any(i in text for i in bob_ids)  # nothing of Bob's in Alice's stream or reply
    assert "artifact.stale" not in text
    rows = await chat.stack.artifacts.list_for_user(BOB)
    assert any(a.status is ArtifactStatus.STALE for a in rows)


async def test_every_affected_user_gets_the_counsel_question() -> None:
    """Artifact ids are unique across users; one shared question id kept only the first user's."""
    chat = Chat()
    for user, thread in ((BOB, "t-b2"), (ALICE, "t-a2")):
        chat.user = user
        card = interrupt_of(
            await chat.say(thread, "Review our patent disclosures: which deserve review?")
        )
        await chat.resume(
            thread,
            card,
            {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}},
        )
    await chat.say("t-a2", "apply the change files")
    for user in (ALICE, BOB):
        questions = [
            a
            for a in await chat.stack.artifacts.list_for_user(user)
            if a.kind == "counsel-questions" and a.status is ArtifactStatus.CURRENT
        ]
        assert len(questions) == 1, user
        assert "P-5" in json.loads(questions[0].content)["question"]
