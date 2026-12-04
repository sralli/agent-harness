"""R41: Permissions in code  (packages: WP04)"""

from tests.support import app_agents, make_ctx
from tests.unit.test_gateway import Counter, Sources

from harness.adapters.memory import MemoryToolCallLog, SystemClock
from harness.core.gateway import CallBudget, Gateway
from harness.domain.types import ToolOutcome


async def test_r41() -> None:
    h = Counter()
    gw = Gateway(
        {"docs.list": h},
        MemoryToolCallLog(),
        CallBudget(5),
        Sources(),
        SystemClock(),
        agents=app_agents(),
    )
    ctx = make_ctx(allowed_tools=("docs.read",))
    res = await gw.call(ctx, "docs.list", {"query": "x"})
    assert res.outcome is ToolOutcome.DENIED and h.calls == 0
