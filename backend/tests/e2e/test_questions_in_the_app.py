"""R4, R15 and R23: questions are asked in the app, and an open question survives a restart.

A question is a WAITING step row, so a rebuilt process shows the same card and the run goes on
from its checkpoint when the person answers.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from tests.support import ALICE
from tests.unit.test_chat_endpoint import Chat, answer_gaps, interrupt_of

from harness.api.wiring import BACKEND
from harness.domain.types import StepStatus

RESEARCH = "Research who already solves room occupancy sensing."
PATENT = "Review our patent disclosures: which deserve counsel review?"


def answer(card: dict[str, object], text: str) -> dict[str, object]:
    return {"kind": "answer", "interruptId": card["id"], "answer": {"answer": text}}


@pytest.fixture
def no_market(tmp_path: Path) -> Path:
    """The fixtures with the venture's Market line removed: segment and geography unstated."""
    world = tmp_path / "fixtures"
    shutil.copytree(BACKEND / "fixtures", world, ignore=shutil.ignore_patterns("__pycache__"))
    overview = world / "venture" / "overview.md"
    overview.write_text(
        "\n".join(x for x in overview.read_text().splitlines() if not x.startswith("Market:"))
    )
    return world


async def scope_of(chat: Chat) -> dict[str, dict[str, str]]:
    rows = [
        r for r in await chat.stack.artifacts.list_for_user(ALICE) if r.kind == "research-scope"
    ]
    scope: dict[str, dict[str, str]] = json.loads(max(rows, key=lambda r: r.version).content)
    return scope


async def test_a_missing_segment_and_geography_are_asked_before_research_goes_on(
    no_market: Path,
) -> None:
    chat = Chat(fixtures=no_market)
    first = interrupt_of(await chat.say("t-q", RESEARCH))
    assert first["reason"] == "question" and "segment" in first["message"]
    second = interrupt_of(await chat.resume("t-q", first, answer(first, "dental clinics")))
    assert "countries or regions" in second["message"]
    done = await chat.resume("t-q", second, answer(second, "Canada"))
    assert done[-1]["outcome"]["type"] == "success"  # the run went on, past the scope gate
    scope = await scope_of(chat)
    assert scope["segment"] == {"state": "known", "value": "dental clinics"}
    assert scope["geography"] == {"state": "known", "value": "Canada"}
    steps = await chat.stack.steps.list_for_run(
        ALICE, first["runId"] if "runId" in first else done[0]["runId"]
    )
    assert {"voice", "publish"} <= {s.phase for s in steps}  # all six phases ran
    assert not [s for s in steps if s.status is StepStatus.WAITING]


async def test_a_request_that_names_segment_and_geography_asks_nothing(no_market: Path) -> None:
    chat = Chat(fixtures=no_market)
    events = await chat.say(
        "t-n", "Research who already sells scheduling software for dental clinics in the US."
    )
    assert events[-1]["outcome"]["type"] == "success"
    scope = await scope_of(chat)
    assert scope["segment"]["value"] == "dental clinics" and scope["geography"]["value"] == "US"


async def test_the_demo_request_asks_nothing() -> None:
    chat = Chat()  # the venture overview states segment, geography and boundary
    events = await chat.say("t-d", RESEARCH)
    assert events[-1]["outcome"]["type"] == "success"


def reply_text(events: list[dict[str, object]]) -> str:
    return "".join(str(e["delta"]) for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


async def test_an_unclear_message_gets_a_clarifying_reply_then_the_next_message_runs() -> None:
    """Like any chat harness: the question is the assistant's reply, the turn ends, nothing
    waits, and the next message carries the conversation so a short answer routes."""
    chat = Chat()
    first = await chat.say("t-hi", "hi")
    assert first[-1]["type"] == "RUN_FINISHED" and first[-1]["outcome"]["type"] == "success"
    question = reply_text(first)
    assert "research" in question.lower() and "patent" in question.lower()
    assert await chat.stack.graph.pending_interrupt(ALICE, "t-hi") is None
    assert not await chat.stack.artifacts.list_for_user(ALICE)  # no Research run happened
    history = [
        {"id": "u1", "role": "user", "content": "I want to look at competitors"},
        {"id": "a1", "role": "assistant", "content": question},
        {"id": "u2", "role": "user", "content": "go ahead"},
    ]
    done = await chat.post("t-hi", messages=history)
    assert done[-1]["outcome"]["type"] == "success"
    assert any(a.kind == "company-list" for a in await chat.stack.artifacts.list_for_user(ALICE))


@pytest.mark.db
async def test_an_open_scope_question_is_shown_again_after_a_restart(
    database_url: str, no_market: Path
) -> None:
    first = Chat(database_url, no_market)
    await first.stack.open()
    card = interrupt_of(await first.say("t-rs", RESEARCH))
    await first.stack.close()
    reborn = Chat(database_url, no_market)  # a restart: nothing remembered in memory
    await reborn.stack.open()
    shown = await reborn.stack.graph.pending_interrupt(ALICE, "t-rs")
    assert shown is not None and shown.interrupt_id == card["id"]
    assert shown.message == card["message"]
    follow = interrupt_of(await reborn.resume("t-rs", card, answer(card, "dental clinics")))
    assert "countries or regions" in follow["message"]  # the run went on from its checkpoint
    await reborn.stack.close()


@pytest.mark.db
async def test_a_clarifying_reply_leaves_nothing_open_after_a_restart(database_url: str) -> None:
    first = Chat(database_url)
    await first.stack.open()
    assert reply_text(await first.say("t-rc", "hello"))
    await first.stack.close()
    reborn = Chat(database_url)
    await reborn.stack.open()
    assert await reborn.stack.graph.pending_interrupt(ALICE, "t-rc") is None
    done = await reborn.say("t-rc", "market research on sensors")
    assert done[-1]["outcome"]["type"] == "success"
    await reborn.stack.close()


async def test_a_missing_note_detail_is_asked_only_for_a_selected_candidate() -> None:
    chat = Chat()
    card = interrupt_of(await chat.say("t-g", PATENT))
    only_inv1 = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    assert interrupt_of(await chat.resume("t-g", card, only_inv1))["reason"] == "approval"
    other = Chat()
    card = interrupt_of(await other.say("t-g2", PATENT))
    both = {
        "kind": "answer",
        "interruptId": card["id"],
        "answer": {"first": "INV-1", "second": "INV-4"},
    }
    ask = interrupt_of(await other.resume("t-g2", card, both))
    assert ask["reason"] == "question" and "INV-4" in ask["message"]
    assert not [a for a in await other.stack.artifacts.list_for_user(ALICE) if a.kind == "form"]
    approval = await answer_gaps(other, "t-g2", ask)  # one question after the other
    assert approval["reason"] == "approval"
    rows = [a for a in await other.stack.artifacts.list_for_user(ALICE) if a.kind == "gap-answers"]
    saved = json.loads(max(rows, key=lambda r: r.version).content)["answers"]
    assert {a["candidate"] for a in saved} == {"INV-4"} and len(saved) == 2


@pytest.mark.db
async def test_an_open_gap_question_is_shown_again_after_a_restart(database_url: str) -> None:
    first = Chat(database_url)
    await first.stack.open()
    card = interrupt_of(await first.say("t-gr", PATENT))
    both = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-4"}}
    ask = interrupt_of(await first.resume("t-gr", card, both))
    await first.stack.close()
    reborn = Chat(database_url)
    await reborn.stack.open()
    shown = await reborn.stack.graph.pending_interrupt(ALICE, "t-gr")
    assert shown is not None and shown.interrupt_id == ask["id"]  # not the selection card
    second = interrupt_of(await reborn.resume("t-gr", ask, answer(ask, "doubles every 5 s")))
    assert second["id"] != ask["id"] and "INV-4" in second["message"]  # the next open question
    done = await reborn.resume("t-gr", second, answer(second, "3 dB above the floor"))
    assert done[-1]["outcome"]["type"] == "success"  # INV-4 stays a draft: no send is requested
    assert not await reborn.stack.approvals.list_pending(ALICE, "t-gr")
    await reborn.stack.close()
