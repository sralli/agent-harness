import pytest
from tests.support import make_ctx

from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryEventSink,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox, check_code
from harness.domain.errors import SandboxViolation
from harness.domain.results import Limits
from harness.domain.types import CodeRunStatus, ToolOutcome

CTX = make_ctx()
SAVE = ("artifacts.save",)
SDK = ["harness_sdk"]


def make() -> SubprocessSandbox:
    gateway = StubGateway(
        MemoryArtifactStore(), MemoryToolCallLog(), SystemClock(), MemoryEventSink()
    )
    return SubprocessSandbox(gateway)


@pytest.mark.parametrize(
    "code",
    [
        "import os",
        "import subprocess",
        "import socket",
        "from os import path",
        "exec('1')",
        "open('/etc/passwd')",
        "__import__('os')",
    ],
)
def test_forbidden_code_is_rejected(code: str) -> None:
    with pytest.raises(SandboxViolation):
        check_code(code, SDK)


async def test_rejected_code_is_a_result_not_an_exception() -> None:
    out = await make().run(CTX, "import os", SDK, Limits(), SAVE)
    assert out.status is CodeRunStatus.REJECTED and out.calls == [] and out.error


async def test_sdk_call_runs_through_the_gateway() -> None:
    code = (
        "from harness_sdk import artifacts, finish\n"
        "r = artifacts.save('k', 'c')\nfinish(r['artifact_id'])"
    )
    out = await make().run(CTX, code, SDK, Limits(), SAVE)
    assert out.status is CodeRunStatus.OK and out.result and out.calls[0].tool == "artifacts.save"
    assert out.calls[0].result.call_key


async def test_denied_tool_comes_back_as_an_outcome() -> None:
    code = "from harness_sdk import call\ncall('patents.search', {'query': 'x'})"
    out = await make().run(CTX, code, SDK, Limits(), ("patents.search",))
    assert out.status is CodeRunStatus.FAILED
    assert out.calls[0].result.outcome is ToolOutcome.DENIED  # research agent has no patents.search


async def test_tool_outside_the_runs_tool_view_is_denied() -> None:
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')"
    out = await make().run(CTX, code, SDK, Limits(), ())
    assert out.calls[0].result.outcome is ToolOutcome.DENIED


async def test_read_only_step_cannot_write() -> None:
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')"
    out = await make().run(make_ctx(read_only=True), code, SDK, Limits(), SAVE)
    assert out.calls[0].result.outcome is ToolOutcome.DENIED


async def test_wall_clock_limit_is_a_partial_result() -> None:
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')\nwhile True:\n    pass"
    out = await make().run(CTX, code, SDK, Limits(wall_seconds=1.5, cpu_seconds=5), SAVE)
    assert out.status is CodeRunStatus.LIMIT_EXCEEDED
    assert len(out.calls) == 1  # the call made before the limit is kept


async def test_sdk_call_limit_keeps_the_calls_made() -> None:
    code = "from harness_sdk import artifacts\nfor i in range(5):\n    artifacts.save('k', str(i))"
    out = await make().run(CTX, code, SDK, Limits(max_sdk_calls=2), SAVE)
    assert out.status is CodeRunStatus.LIMIT_EXCEEDED and len(out.calls) == 2


async def test_close_run_and_cleanup_are_safe_when_idle() -> None:
    box = make()
    await box.close_run("nothing")
    assert await box.cleanup_orphans() == 0
