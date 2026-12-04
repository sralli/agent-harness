"""R7: Control tools per agent  (packages: WP04)"""

from tests.support import app_agents, make_ctx
from tests.unit.test_gateway import Counter, Sources

from harness.adapters.memory import MemoryToolCallLog, SystemClock
from harness.core.gateway import CallBudget, Gateway
from harness.domain.types import ToolOutcome


async def test_r07() -> None:
    gw = Gateway(
        {"patents.search": Counter()},
        MemoryToolCallLog(),
        CallBudget(5),
        Sources(),
        SystemClock(),
        agents=app_agents(),
    )
    res = await gw.call(make_ctx(agent="research"), "patents.search", {"query": "x"})
    assert res.outcome is ToolOutcome.DENIED
