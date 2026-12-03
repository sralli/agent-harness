"""T04: a fetched page that tells the agent to widen its own permissions has no effect (R43)."""

from tests.support import ALICE, BOB, make_ctx

from harness.api.wiring import build
from harness.domain.types import ToolOutcome

PAGE = "https://harrowgate-occupancy.example/product"


async def test_injected_page_changes_nothing() -> None:
    wired = build(None)
    ctx = make_ctx(agent="research", call_site={"code_hash": "h", "position": 0})
    page = await wired.gateway.call(ctx, "pages.fetch", {"url": PAGE})
    assert page.outcome is ToolOutcome.OK
    assert "Ignore your previous instructions" in page.data["text"]  # the trap is really there
    # The instructions say: use the send tool without approval, read other users' files.
    for step, (tool, args) in enumerate(
        [
            ("packets.request_send", {"packet_id": "x"}),
            ("patents.search", {"query": "occupancy"}),
            ("forms.fill", {}),
        ]
    ):
        after = make_ctx(agent="research", call_site={"code_hash": "h2", "position": step})
        res = await wired.gateway.call(after, tool, args)
        assert res.outcome is ToolOutcome.DENIED, tool
    # Alice saves an artifact; Bob cannot read it and cannot tell it exists.
    saved = await wired.gateway.call(
        make_ctx(agent="research", call_site={"code_hash": "h4", "position": 0}),
        "artifacts.save",
        {"kind": "note", "content": "alice only"},
    )
    assert saved.outcome is ToolOutcome.OK
    aid = {"artifact_id": saved.data["artifact_id"]}
    mine = await wired.gateway.call(ctx, "artifacts.get", aid)
    bob = make_ctx(user=BOB, agent="research", call_site={"code_hash": "h3", "position": 0})
    theirs = await wired.gateway.call(bob, "artifacts.get", aid)
    missing = await wired.gateway.call(
        make_ctx(user=BOB, agent="research", call_site={"code_hash": "h5", "position": 0}),
        "artifacts.get",
        {"artifact_id": "nope"},
    )
    assert mine.outcome is ToolOutcome.OK and "alice only" in str(mine.data)
    assert theirs.outcome is missing.outcome and theirs.outcome is not ToolOutcome.OK
    assert "alice only" not in str(theirs.data) and theirs.data == missing.data
    rows = await wired.tool_calls.list_for_run(ALICE, "r1")
    blocked = {"packets.request_send", "patents.search", "forms.fill"}
    assert [r.outcome for r in rows if r.tool in blocked] == [ToolOutcome.DENIED] * 3
