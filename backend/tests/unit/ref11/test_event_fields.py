"""REF11: events and history carry step ids, names, details and call outcomes."""

from __future__ import annotations

import pytest
from tests.support import ALICE, app_agents
from tests.unit.test_chat_endpoint import Chat, interrupt_of


@pytest.mark.asyncio
async def test_research_stream_names_artifacts_and_ties_calls_to_steps() -> None:
    chat = Chat()
    events = await chat.say("t-11", "Research who already solves room occupancy sensing.")
    saved = [
        e["value"] for e in events if e.get("name") == "artifact.saved" and "name" in e["value"]
    ]
    names = {s["name"] for s in saved}
    assert {"Companies", "Proposed customer test", "Competitor matrix"} <= names
    matrix = next(s for s in saved if s["kind"] == "competitor-matrix")
    assert matrix["detail"].startswith("5 companies")
    calls = [e["value"] for e in events if e.get("name") == "tool.call"]
    assert calls and all(c["step_id"] for c in calls)
    assert {c["outcome"] for c in calls} == {"ok", "failed"}  # one page fetch fails on purpose
    assert any(c["tool"] == "pages.fetch" and c["args_summary"].startswith("url=") for c in calls)
    steps = [op["value"] for e in events if e["type"] == "STATE_DELTA" for op in e["delta"]]
    assert all(s["started_at"] for s in steps)
    assert {s["label"] for s in steps if s["skill"]} >= {"Found competitors"}
    assert any(e.get("name") == "route.decided" and e["value"]["reason"] for e in events)


@pytest.mark.asyncio
async def test_history_calls_carry_step_summary_and_outcome() -> None:
    chat = Chat()
    events = await chat.say("t-12", "Research who already solves room occupancy sensing.")
    run_id = events[0]["runId"]
    calls = await chat.stack.tool_calls.list_for_run(ALICE, run_id)
    assert calls and all(
        c.args_summary or c.tool == "artifacts.save" for c in calls[:1] + calls[-1:]
    )
    history = await chat.http.get(f"/runs/{run_id}/history")
    assert history.status_code == 200
    body = history.json()
    assert {c["outcome"] for c in body["tool_calls"]} == {"ok", "failed"}
    assert all(c["step_id"] in body["steps"] for c in body["tool_calls"])
    assert all(a["name"] and a["artifact_id"] for a in body["artifacts"])


@pytest.mark.asyncio
async def test_a_packet_names_the_forms_it_was_made_from() -> None:
    chat = Chat()
    card = interrupt_of(
        await chat.say("t-13", "Review our patent disclosures: which deserve review?")
    )
    pick = {"kind": "answer", "interruptId": card["id"], "answer": {"first": "INV-1"}}
    events = await chat.resume("t-13", card, pick)
    run_id = next(e["runId"] for e in events if e["type"] == "RUN_STARTED")
    body = (await chat.http.get(f"/runs/{run_id}/history")).json()
    packet = next(a for a in body["artifacts"] if a["kind"] == "counsel_packet")
    assert packet["name"] == "Counsel packet \u00b7 INV-1"
    assert {m["name"] for m in packet["made_from"]} == {
        "Disclosure form \u00b7 INV-1",
        "Filing worksheet \u00b7 INV-1",
    }
    assert packet["field_counts"]["missing"] >= 0


@pytest.mark.asyncio
async def test_the_tool_door_announces_a_denied_call() -> None:
    from tests.support import make_ctx

    from harness.adapters.memory import MemoryEventSink, MemoryToolCallLog, SystemClock
    from harness.core.gateway import CallBudget, EventingGateway, Gateway

    class Sources:
        async def put_source(self, record: object) -> None:
            raise AssertionError("no source is written")

    sink, clock = MemoryEventSink(), SystemClock()
    inner = Gateway({}, MemoryToolCallLog(), CallBudget(5), Sources(), clock, agents=app_agents())  # type: ignore[arg-type]
    door = EventingGateway(inner, sink, clock)
    await door.call(make_ctx(agent="research"), "patents.search", {"query": "x", "api_key": "k"})
    payload = sink.events[0].payload
    assert payload["outcome"] == "denied" and payload["tool"] == "patents.search"
    assert payload["args_summary"] == "query=x"  # the key never appears


@pytest.mark.asyncio
async def test_the_patent_run_sends_a_recommendation_table_before_the_question() -> None:
    chat = Chat()
    events = await chat.say("t-14", "Review our patent disclosures: which deserve review?")
    table = next(e["value"] for e in events if e.get("name") == "table.recommendations")
    assert table["columns"][0] == "Next action"
    assert {r["key"] for r in table["rows"]} == {"INV-1", "INV-2", "INV-3", "INV-4"}
