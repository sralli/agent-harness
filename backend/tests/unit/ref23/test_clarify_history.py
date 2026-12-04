"""A reply that is not a piece of work (a router question, a readiness answer) still has a run the
page can load history for, and the thread's earlier work stays in what it shows."""

from __future__ import annotations

import pytest
from tests.support import ALICE
from tests.unit.test_chat_endpoint import Chat

RESEARCH = "Research who already solves room occupancy sensing."


async def history(chat: Chat, run_id: str) -> dict[str, object]:
    resp = await chat.http.get(f"/runs/{run_id}/history")
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.parametrize("unclear", ["hmm", "are the packets ready?"])
async def test_history_of_a_reply_only_run_loads_and_keeps_earlier_work(unclear: str) -> None:
    chat = Chat()
    first = await chat.say("t-c", RESEARCH)
    before = await history(chat, first[0]["runId"])
    second = await chat.say("t-c", unclear)
    assert second[-1]["type"] == "RUN_FINISHED"
    assert await chat.stack.runs.get(ALICE, second[0]["runId"]) is not None
    after = await history(chat, second[0]["runId"])
    assert before["artifacts"], "the research run saved outputs"
    saved = {a["artifact_id"] for a in after["artifacts"]}  # type: ignore[index,union-attr]
    assert saved >= {a["artifact_id"] for a in before["artifacts"]}  # type: ignore[index,union-attr]
