import pytest

from harness.adapters.memory import MemoryArtifactStore
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox, check_code
from harness.domain.context import StepContext
from harness.domain.errors import LimitExceeded, SandboxViolation
from harness.domain.results import Limits

CTX = StepContext(user_id="u", run_id="r", step_id="r-s0", agent="research")


def make() -> SubprocessSandbox:
    return SubprocessSandbox(StubGateway(MemoryArtifactStore()))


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
        check_code(code, ["harness_sdk"])


async def test_sdk_call_runs_through_the_gateway() -> None:
    code = (
        "from harness_sdk import artifacts, finish\n"
        "r = artifacts.save('k', 'c')\nfinish(r['artifact_id'])"
    )
    out = await make().run(CTX, code, ["harness_sdk"], Limits())
    assert out.ok and out.result and out.calls[0].tool == "artifacts.save"


async def test_denied_tool_comes_back_as_an_error() -> None:
    code = "from harness_sdk import call\ncall('patents.search', {'query': 'x'})"
    out = await make().run(CTX, code, ["harness_sdk"], Limits())
    assert not out.ok and not out.calls[0].result.ok  # research agent has no patents.search


async def test_wall_clock_limit() -> None:
    with pytest.raises(LimitExceeded):
        await make().run(CTX, "while True:\n    pass", [], Limits(wall_seconds=0.5, cpu_seconds=5))


async def test_sdk_call_limit() -> None:
    code = "from harness_sdk import artifacts\nfor i in range(5):\n    artifacts.save('k', str(i))"
    with pytest.raises(LimitExceeded):
        await make().run(CTX, code, ["harness_sdk"], Limits(max_sdk_calls=2))
