"""WP04 acceptance tests for the tool door."""

import asyncio
from typing import Any

from tests.support import ALICE, app_agents, make_ctx

from harness.adapters.memory import MemoryToolCallLog, SystemClock
from harness.core.gateway import CallBudget, Gateway, RetryPolicy
from harness.domain.context import CallSite, StepContext
from harness.domain.errors import ToolFailure
from harness.domain.records import SourceRecord
from harness.domain.types import ToolOutcome


class Sources:
    def __init__(self) -> None:
        self.rows: list[SourceRecord] = []

    async def put_source(self, record: SourceRecord) -> None:
        self.rows.append(record)


class Counter:
    def __init__(self, behaviour: str = "ok") -> None:
        self.calls = 0
        self.behaviour = behaviour

    async def __call__(self, ctx: StepContext, args: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        if self.behaviour == "hang":
            await asyncio.sleep(5)
        if self.behaviour == "fail":
            raise ToolFailure("boom")
        return {"items": []}


def build(
    handler: Counter, tool: str = "docs.list", budget: int = 50
) -> tuple[Gateway, MemoryToolCallLog, Sources]:
    log, sources = MemoryToolCallLog(), Sources()
    gw = Gateway(
        {tool: handler},
        log,
        CallBudget(budget),
        sources,
        SystemClock(),
        RetryPolicy(max_retries=2, timeout_seconds=0.01),
        agents=app_agents(),
    )
    return gw, log, sources


async def test_denied_tool_has_no_effect_is_logged_and_readable() -> None:
    h = Counter()
    gw, log, _ = build(h, "patents.search")
    res = await gw.call(make_ctx(agent="research"), "patents.search", {"query": "x"})
    assert res.outcome is ToolOutcome.DENIED and res.error and "permission denied" in res.error
    assert h.calls == 0
    rows = await log.list_for_run(ALICE, "r1")
    assert [r.outcome for r in rows] == [ToolOutcome.DENIED]


async def test_step_tool_view_and_read_only_deny() -> None:
    gw, _, _ = build(Counter())
    narrowed = make_ctx(agent="patent", allowed_tools=("docs.read",))
    assert (await gw.call(narrowed, "docs.list", {"query": "x"})).outcome is ToolOutcome.DENIED
    ro = make_ctx(agent="patent", read_only=True)
    res = await gw.call(ro, "artifacts.save", {"kind": "k", "content": "c"})
    assert res.outcome is ToolOutcome.DENIED


async def test_same_call_key_runs_once() -> None:
    h = Counter()
    gw, _, _ = build(h)
    ctx = make_ctx(agent="patent", call_site=CallSite(code_hash="h", position=0))
    a = await gw.call(ctx, "docs.list", {"query": "x"})
    b = await gw.call(ctx, "docs.list", {"query": "x"})
    assert h.calls == 1 and a.call_key == b.call_key and b.outcome is ToolOutcome.OK


async def test_safe_tool_timeout_retries_twice_then_partial() -> None:
    h = Counter("hang")
    gw, _, _ = build(h)
    res = await gw.call(make_ctx(agent="patent"), "docs.list", {"query": "x"})
    assert h.calls == 3 and res.outcome is ToolOutcome.TIMEOUT
    assert res.error and res.error.startswith("partial")


async def test_unsafe_tool_timeout_is_unknown_and_not_retried() -> None:
    h = Counter("hang")
    gw, _, _ = build(h, "artifacts.save")
    res = await gw.call(make_ctx(), "artifacts.save", {"kind": "k", "content": "c"})
    assert h.calls == 1 and res.outcome is ToolOutcome.UNKNOWN


async def test_budget_exhausted_is_logged_and_charges_only_real_attempts() -> None:
    h = Counter()
    gw, log, _ = build(h, budget=2)
    ctx = lambda n: make_ctx(agent="patent", call_site=CallSite(code_hash="h", position=n))  # noqa: E731
    await gw.call(ctx(0), "docs.list", {"query": "a"})
    await gw.call(ctx(0), "docs.list", {"query": "a"})  # reused: free
    await gw.call(ctx(1), "docs.list", {"query": "b"})
    res = await gw.call(ctx(2), "docs.list", {"query": "c"})
    assert res.outcome is ToolOutcome.BUDGET_EXHAUSTED and h.calls == 2
    assert len(await log.list_for_run(ALICE, "r1")) == 3  # earlier work kept


async def test_fetched_page_is_saved_as_source_with_content_hash() -> None:
    async def fetch(ctx: StepContext, args: dict[str, Any]) -> dict[str, Any]:
        return {"source_id": "src_1", "content_hash": "x", "text": "hello"}

    log, sources = MemoryToolCallLog(), Sources()
    gw = Gateway(
        {"pages.fetch": fetch}, log, CallBudget(5), sources, SystemClock(), agents=app_agents()
    )
    res = await gw.call(make_ctx(), "pages.fetch", {"url": "https://a.test"})
    assert res.tag == "data" and len(sources.rows) == 1
    assert len(sources.rows[0].content_hash) == 64


async def test_request_tool_needs_approval_and_bad_input_fails() -> None:
    gw, _, _ = build(Counter())
    ctx = make_ctx(agent="patent")
    res = await gw.call(ctx, "packets.request_send", {"packet_id": "p", "version": 1})
    assert res.outcome is ToolOutcome.APPROVAL_REQUIRED
    bad = await gw.call(make_ctx(agent="patent"), "docs.list", {"nope": 1})
    assert bad.outcome is ToolOutcome.FAILED


async def test_budget_survives_restart_by_reading_the_call_log() -> None:
    log, sources = MemoryToolCallLog(), Sources()
    first = Gateway(
        {"docs.list": Counter()}, log, CallBudget(2), sources, SystemClock(), agents=app_agents()
    )
    for n in range(2):
        site = CallSite(code_hash="h", position=n)
        await first.call(make_ctx(agent="patent", call_site=site), "docs.list", {"query": str(n)})
    h = Counter()
    second = Gateway(
        {"docs.list": h}, log, CallBudget(2), sources, SystemClock(), agents=app_agents()
    )
    site = CallSite(code_hash="h", position=2)
    res = await second.call(
        make_ctx(agent="patent", call_site=site), "docs.list", {"query": "again"}
    )
    assert res.outcome is ToolOutcome.BUDGET_EXHAUSTED and h.calls == 0
