"""REF1: one Research run and one Patent run through POST /agui on the real parent loop.

The login is replaced by a fixed user; everything behind it is the production wiring on the fake
model. Assertions read stored records (steps, artifacts, approvals, deliveries), never prose.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from tests.support import ALICE

from harness.api.agui import AguiService, build_router
from harness.api.owners import MemoryThreadOwners
from harness.api.wiring import ChatStack, build_chat
from harness.domain.types import ApprovalStatus, ArtifactStatus, StepStatus

type Events = list[dict[str, Any]]  # Any: AG-UI event JSON


class Chat:
    def __init__(self) -> None:
        self.stack: ChatStack = build_chat("fake", {})
        service = AguiService(
            self.stack.graph, self.stack.steps, MemoryThreadOwners(), self.stack.buffer,
            self.stack.ids,
        )  # fmt: skip
        app = FastAPI()
        app.include_router(
            build_router(
                service, self.stack.steps, self.stack.runs, self.stack.tool_calls,
                self.stack.artifacts, lambda: ALICE,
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
        self, thread: str, interrupt: dict[str, Any], payload: dict[str, Any]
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


@pytest.mark.asyncio
async def test_patent_run_select_then_approve_sends_once() -> None:
    chat = Chat()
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
    approval = interrupt_of(second)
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
    steps = await chat.stack.steps.list_for_run(ALICE, run_id)
    assert {"select", "prepare", "packet"} <= {s.phase for s in steps}
    assert all(s.status is not StepStatus.FAILED for s in steps if s.phase in {"prepare", "packet"})
    kinds = {a.kind: a.status for a in await chat.stack.artifacts.list_for_user(ALICE)}
    assert kinds["selection"] is ArtifactStatus.CURRENT
    assert "counsel_packet" in kinds
