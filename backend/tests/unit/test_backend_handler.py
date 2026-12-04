"""INT: BackendToolHandler turns backend outcomes into what the Gateway retries or stops on."""

from typing import Any

import pytest
from tests.support import ALICE, app_agents, make_ctx

from harness.adapters.memory import MemoryEvidenceStore, MemoryToolCallLog, SystemClock
from harness.core.gateway import CallBudget, Gateway, RetryPolicy, backend_handlers
from harness.domain.context import StepContext
from harness.domain.results import ToolResult
from harness.domain.types import ToolOutcome

SAFE = ("docs.list", {"query": "x"})
UNSAFE = ("artifacts.save", {"kind": "k", "content": "c"})


class StubBackend:
    """Answers every call with one fixed outcome and counts the calls."""

    def __init__(self, outcome: ToolOutcome) -> None:
        self.outcome = outcome
        self.calls = 0

    def names(self) -> list[str]:
        return [SAFE[0], UNSAFE[0]]

    async def call(
        self, ctx: StepContext, tool: str, args: dict[str, Any]
    ) -> ToolResult:  # Any: JSON payload
        self.calls += 1
        return ToolResult(tool=tool, outcome=self.outcome, call_key="backend", error="stub says so")


async def run(
    outcome: ToolOutcome, tool: str, args: dict[str, Any]
) -> tuple[ToolResult, MemoryToolCallLog, StubBackend]:  # Any: JSON payload
    backend, log = StubBackend(outcome), MemoryToolCallLog()
    gateway = Gateway(
        backend_handlers(backend),
        log,
        CallBudget(50),
        MemoryEvidenceStore(),
        SystemClock(),
        RetryPolicy(max_retries=2, timeout_seconds=1.0),
        agents=app_agents(),
    )
    res = await gateway.call(make_ctx(agent="patent"), tool, args)
    return res, log, backend


@pytest.mark.parametrize(
    ("outcome", "tool", "args", "want", "attempts"),
    [
        (ToolOutcome.TIMEOUT, *SAFE, ToolOutcome.TIMEOUT, 3),  # safe: retried, then partial
        (ToolOutcome.FAILED, *SAFE, ToolOutcome.FAILED, 3),  # safe: retried too
        (ToolOutcome.TIMEOUT, *UNSAFE, ToolOutcome.UNKNOWN, 1),  # never retried, never assumed
        (ToolOutcome.FAILED, *UNSAFE, ToolOutcome.FAILED, 1),
    ],
)
async def test_backend_outcome_decides_what_the_gateway_does_next(
    outcome: ToolOutcome,
    tool: str,
    args: dict[str, Any],  # Any: JSON payload
    want: ToolOutcome,
    attempts: int,
) -> None:
    res, log, backend = await run(outcome, tool, args)
    assert res.outcome is want
    assert backend.calls == attempts
    rows = await log.list_for_run(ALICE, "r1")
    assert [(r.tool, r.outcome, r.attempt) for r in rows] == [(tool, want, attempts)]
