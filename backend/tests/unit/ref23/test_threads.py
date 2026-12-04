"""REF23: the thread list and the stored conversation, on the real parent loop and the fake model.

The login is replaced by a fixed user and the stores are in memory; the per-user separation on
Postgres is in test_threads_pg.py. Assertions read stored records and event names, never prose.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import httpx
from fastapi import FastAPI
from tests.support import ALICE, BOB
from tests.unit.test_chat_endpoint import answer_gaps, interrupt_of

from harness.adapters.memory import SystemClock
from harness.adapters.memory_threads import MemoryThreads, MemoryTurns
from harness.api.agui import AguiService, build_router
from harness.api.threads import ThreadList, ThreadMessagesReader, TurnLog, build_threads_router
from harness.api.wiring import build_chat

RESEARCH = "Research who already solves room occupancy sensing."
PATENT = "Review our patent disclosures: which deserve counsel review?"


class Rig:
    def __init__(self) -> None:
        self.user: UUID = ALICE
        self.stack = stack = build_chat("fake", {})
        self.threads = threads = MemoryThreads(SystemClock())
        self.turns = turns = MemoryTurns()
        listing = ThreadList(threads, stack.runs, stack.steps, stack.graph, stack.ids, stack.clock)
        service = AguiService(
            stack.graph, stack.steps, threads, stack.buffer, stack.ids, stack.artifacts,
            log=TurnLog(threads, turns, stack.clock),
        )  # fmt: skip
        self.app = app = FastAPI()
        who = lambda: self.user  # noqa: E731
        app.include_router(
            build_router(
                service, stack.steps, stack.runs, stack.tool_calls, stack.artifacts, who,
                stack.model_mode, stack.capabilities,
            )
        )  # fmt: skip
        reader = ThreadMessagesReader(listing, turns, stack.runs, stack.graph)
        app.include_router(build_threads_router(listing, reader, who))
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")

    async def post(self, thread: str, **body: Any) -> list[dict[str, Any]]:  # Any: AG-UI JSON
        full = {"threadId": thread, "runId": "c", "state": {}, "tools": [], "context": [],
                "forwardedProps": {}, "messages": [], **body}  # fmt: skip
        resp = await self.http.post("/agui", json=full, headers={"accept": "text/event-stream"})
        assert resp.status_code == 200, resp.text
        return [json.loads(x[6:]) for x in resp.text.splitlines() if x.startswith("data: ")]

    async def say(self, thread: str, text: str) -> list[dict[str, Any]]:
        return await self.post(
            thread, messages=[{"id": f"u-{text[:6]}", "role": "user", "content": text}]
        )

    async def resume(self, thread: str, card: dict[str, Any], payload: Any) -> list[dict[str, Any]]:
        entry = {"interruptId": card["id"], "status": "resolved", "payload": payload}
        return await self.post(thread, resume=[entry])

    async def messages(self, thread: str) -> dict[str, Any]:
        resp = await self.http.get(f"/threads/{thread}/messages")
        assert resp.status_code == 200, resp.text
        return resp.json()


def shown(events: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """What the chat draws from a stream: the text and the card names, in order."""
    out: list[tuple[str, str]] = []
    text = ""
    for e in events:
        if e["type"] == "TEXT_MESSAGE_CONTENT":
            text += e["delta"]
        elif e["type"] == "TEXT_MESSAGE_END":
            out.append(("text", text))
            text = ""
        elif e["type"] == "CUSTOM" and e["name"] in CARD_NAMES:
            out.append((e["name"], json.dumps(e["value"], sort_keys=True)))
    return out


CARD_NAMES = {
    "table.competitors", "table.recommendations", "report.ready", "document.ready",
    "capabilities", "change.summary", "change.result", "route.decided",
}  # fmt: skip


async def test_a_reload_shows_the_same_turns_as_live() -> None:
    rig = Rig()
    live = await rig.say("t-1", RESEARCH)
    stored = await rig.messages("t-1")
    assert [t["user"]["text"] for t in stored["turns"]] == [RESEARCH]
    assert shown(stored["turns"][0]["events"]) == shown(live)
    names = {e["name"] for e in stored["turns"][0]["events"] if e["type"] == "CUSTOM"}
    assert {"table.competitors", "report.ready", "document.ready"} <= names
    assert stored["pending"] is None and stored["turns"][0]["status"] == "done"


async def test_a_clarify_reply_is_restored_with_its_welcome_card() -> None:
    rig = Rig()
    live = await rig.say("t-2", RESEARCH)
    clarify = await rig.say("t-2", "hmm")
    stored = await rig.messages("t-2")
    assert [t["run_id"] for t in stored["turns"]] == [live[0]["runId"], clarify[0]["runId"]]
    assert shown(stored["turns"][1]["events"]) == shown(clarify)
    assert any(k == "capabilities" for k, _ in shown(stored["turns"][1]["events"]))


async def test_an_open_approval_survives_a_reload_and_can_be_answered() -> None:
    rig = Rig()
    first = await rig.say("t-3", PATENT)
    card = interrupt_of(first)
    chosen = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    second = await rig.resume("t-3", card, chosen)
    approval = await answer_gaps(rig, "t-3", interrupt_of(second))  # type: ignore[arg-type]
    assert approval["reason"] == "approval"
    stored = await rig.messages("t-3")
    assert len(stored["turns"]) == 1  # one run, answered in several requests
    assert stored["pending"]["id"] == approval["id"] and stored["pending"]["reason"] == "approval"
    assert stored["pending"]["metadata"]["approval_id"] == approval["metadata"]["approval_id"]
    assert stored["thread"]["status"] == "waiting"
    meta = stored["pending"]["metadata"]
    decision = {
        "kind": "approval", "interruptId": stored["pending"]["id"],
        "approvalId": meta["approval_id"],
        "fingerprint": meta["fingerprint"], "decision": "approve",
    }  # fmt: skip
    done = await rig.resume("t-3", stored["pending"], decision)
    assert done[-1]["outcome"]["type"] == "success"
    after = await rig.messages("t-3")
    assert after["pending"] is None and after["thread"]["status"] == "blocked"  # how the run ended
    texts = [e for e in after["turns"][0]["events"] if e["type"] == "TEXT_MESSAGE_CONTENT"]
    assert len(texts) >= 2  # the replies of each request are kept in order


async def test_titles_ordering_status_and_creating_an_empty_chat() -> None:
    rig = Rig()
    await rig.say("t-a", "  Research   who solves room occupancy sensing, and then " + "x" * 80)
    await rig.say("t-b", PATENT)
    made = (await rig.http.post("/threads")).json()
    listing = (await rig.http.get("/threads")).json()
    by_id = {t["id"]: t for t in listing}
    assert by_id["t-a"]["title"].startswith("Research who solves room occupancy sensing, and then")
    assert len(by_id["t-a"]["title"]) <= 61
    assert by_id["t-b"]["status"] == "waiting" and by_id["t-b"]["agent"] == "patent"
    assert by_id["t-a"]["status"] == "done"
    assert made["title"] == "New chat" and made["status"] == "new"
    assert by_id[made["id"]]["status"] == "new"
    stamps = [t["updated_at"] for t in listing]
    assert stamps == sorted(stamps, reverse=True)
    assert listing[0]["id"] == made["id"]  # the newest first
    await rig.say(made["id"], "Hello there")  # a message names the empty chat
    assert (
        next(t for t in (await rig.http.get("/threads")).json() if t["id"] == made["id"])["title"]
        == "Hello there"
    )


async def test_rename_and_delete_hide_only_that_thread() -> None:
    rig = Rig()
    await rig.say("t-x", RESEARCH)
    await rig.say("t-y", "hmm")
    renamed = await rig.http.patch("/threads/t-x", json={"title": "  Occupancy   sensing "})
    assert renamed.status_code == 200 and renamed.json()["title"] == "Occupancy sensing"
    assert (await rig.http.patch("/threads/t-x", json={"title": "   "})).status_code == 422
    await rig.say("t-x", "hmm")  # a later message never undoes a rename
    assert (await rig.messages("t-x"))["thread"]["title"] == "Occupancy sensing"
    run_id = (await rig.messages("t-x"))["turns"][0]["run_id"]
    assert (await rig.http.delete("/threads/t-x")).status_code == 204
    ids = [t["id"] for t in (await rig.http.get("/threads")).json()]
    assert ids == ["t-y"]
    assert (await rig.http.get("/threads/t-x/messages")).status_code == 404
    assert (await rig.http.delete("/threads/t-x")).status_code == 404
    saved = await rig.stack.artifacts.list_for_user(ALICE)
    assert saved and await rig.stack.runs.get(ALICE, run_id) is not None  # the audit trail stays
    assert (await rig.http.get(f"/runs/{run_id}/history")).status_code == 200
    resp = await rig.http.post(
        "/agui",
        json={"threadId": "t-x", "runId": "c", "state": {}, "tools": [], "context": [],
              "forwardedProps": {}, "messages": [{"id": "u", "role": "user", "content": "hi"}]},
    )  # fmt: skip
    assert resp.status_code == 404  # a deleted chat is not written to


async def test_another_persons_thread_is_not_found_everywhere() -> None:
    rig = Rig()
    await rig.say("t-alice", RESEARCH)
    rig.user = BOB
    assert (await rig.http.get("/threads")).json() == []
    for call in (
        rig.http.get("/threads/t-alice/messages"),
        rig.http.patch("/threads/t-alice", json={"title": "mine now"}),
        rig.http.delete("/threads/t-alice"),
    ):
        assert (await call).status_code == 404
    resp = await rig.http.post(
        "/agui",
        json={"threadId": "t-alice", "runId": "c", "state": {}, "tools": [], "context": [],
              "forwardedProps": {}, "messages": [{"id": "u", "role": "user", "content": "hi"}]},
    )  # fmt: skip
    assert resp.status_code == 404
    rig.user = ALICE
    assert [t["id"] for t in (await rig.http.get("/threads")).json()] == ["t-alice"]
