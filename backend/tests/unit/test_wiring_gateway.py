"""INT: the wired gateway runs fixture tools and logs every call."""

from tests.support import ALICE, make_ctx

from harness.api.wiring import build
from harness.domain.types import ToolOutcome


async def test_wired_gateway_reaches_a_fixture_tool_and_logs_it() -> None:
    wired = build(None)
    ctx = make_ctx(agent="patent", call_site={"code_hash": "h", "position": 0})
    res = await wired.gateway.call(ctx, "docs.list", {"query": "calibration"})
    assert res.outcome is ToolOutcome.OK
    assert res.data["items"]
    rows = await wired.tool_calls.list_for_run(ALICE, "r1")
    assert [(r.tool, r.outcome, r.call_key) for r in rows] == [
        ("docs.list", ToolOutcome.OK, res.call_key)
    ]


async def test_wired_gateway_still_denies_before_the_backend() -> None:
    wired = build(None)
    res = await wired.gateway.call(make_ctx(agent="research"), "patents.search", {"query": "x"})
    assert res.outcome is ToolOutcome.DENIED
    rows = await wired.tool_calls.list_for_run(ALICE, "r1")
    assert [(r.tool, r.outcome, r.attempt) for r in rows] == [
        ("patents.search", ToolOutcome.DENIED, 0)
    ]


async def test_wired_door_raises_a_pending_approval_for_a_send_request() -> None:
    wired = build(None)
    ctx = make_ctx(agent="patent", call_site={"code_hash": "h", "position": 0})
    saved = await wired.gateway.call(ctx, "artifacts.save", {"kind": "packet", "content": "{}"})
    args = {"packet_id": saved.data["artifact_id"], "version": saved.data["version"]}
    res = await wired.gateway.call(
        make_ctx(agent="patent", call_site={"code_hash": "h", "position": 1}),
        "packets.request_send",
        args,
    )
    assert res.outcome is ToolOutcome.APPROVAL_REQUIRED
    pending = await wired.approvals.get(ALICE, res.data["approval_id"])
    assert pending is not None and pending.fingerprint == res.data["fingerprint"]
    assert pending.packet_id == args["packet_id"] and pending.packet_version == args["version"]
