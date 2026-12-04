"""R40: Call limits, timeouts, bounded retries  (packages: WP04)"""

from tests.support import app_agents, make_ctx
from tests.unit.test_gateway import (
    Counter,
    Sources,
    test_budget_survives_restart_by_reading_the_call_log,
)

from harness.adapters.memory import MemoryToolCallLog, SystemClock
from harness.core.gateway import CallBudget, Gateway, RetryPolicy
from harness.domain.types import ToolOutcome


async def test_r40() -> None:
    h = Counter("hang")
    gw = Gateway(
        {"docs.list": h},
        MemoryToolCallLog(),
        CallBudget(5),
        Sources(),
        SystemClock(),
        RetryPolicy(timeout_seconds=0.01),
        agents=app_agents(),
    )
    res = await gw.call(make_ctx(agent="patent"), "docs.list", {"query": "x"})
    assert h.calls == 3 and res.outcome is ToolOutcome.TIMEOUT
    gw2 = Gateway(
        {"docs.list": Counter()},
        MemoryToolCallLog(),
        CallBudget(0),
        Sources(),
        SystemClock(),
        agents=app_agents(),
    )
    assert (
        await gw2.call(make_ctx(agent="patent"), "docs.list", {"query": "x"})
    ).outcome is ToolOutcome.BUDGET_EXHAUSTED


async def test_r40_limit_holds_after_restart() -> None:
    await test_budget_survives_restart_by_reading_the_call_log()
