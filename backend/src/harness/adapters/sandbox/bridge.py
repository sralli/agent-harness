"""The code-mode bridge: line protocol between the runner and the code it started.

The code side is `harness_sdk.client` (writes a request line on stdout, reads the reply on stdin).
This side serves it: each request becomes a ToolPort call carrying the StepContext with the
call position. The runner supplies a process (a local subprocess, or `docker exec` into the run's
container); nothing here knows which. The container has no network, so the only channel in or out
is the attached stdio of that process.
"""

from __future__ import annotations

import asyncio
import json
import signal
import sys
from pathlib import Path
from typing import Any

from harness.domain.context import CallSite, StepContext
from harness.domain.results import CodeRunResult, Limits, SdkCall, ToolResult
from harness.domain.types import CodeRunStatus
from harness.ports import ToolPort

REQ = "\x00SDK "
DONE = "\x00DONE "
_EXIT_CPU = {-signal.SIGXCPU, 128 + signal.SIGXCPU}  # killed by the CPU rlimit (local, docker)
_EXIT_KILLED = {-signal.SIGKILL, 128 + signal.SIGKILL}  # kernel OOM kill (local, docker)

_PRELUDE = """
import json, os, resource, sys, tempfile
P = json.loads({payload!r})
resource.setrlimit(resource.RLIMIT_CPU, (P["cpu"], P["cpu"]))
if P["as_limit"]:
    resource.setrlimit(resource.RLIMIT_AS, (P["as_limit"], P["as_limit"]))
import socket
def _deny(*a, **k):
    raise OSError("network is disabled in the sandbox")
socket.socket.connect = socket.socket.connect_ex = _deny
socket.create_connection = socket.getaddrinfo = _deny
sys.path[:0] = P["paths"]
if P["scripts"]:
    root = tempfile.mkdtemp()
    for rel, text in P["scripts"].items():
        dest = os.path.join(root, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w") as fh:
            fh.write(text)
    sys.path.insert(0, root)
exec(compile(P["code"], "<sandbox>", "exec"), {{"__name__": "__main__"}})
"""


def bootstrap(
    code: str,
    limits: Limits,
    sdk_dir: str,
    scripts_dir: Path | None,
    cap_address_space: bool,
) -> str:
    """The `-c` program that locks the interpreter down, then runs `code`."""
    scripts = (
        {str(p.relative_to(scripts_dir)): p.read_text() for p in sorted(scripts_dir.rglob("*.py"))}
        if scripts_dir
        else {}
    )
    payload = json.dumps(
        {
            "code": code,
            "cpu": limits.cpu_seconds,
            "as_limit": limits.memory_mb * 1024 * 1024
            if cap_address_space and sys.platform != "darwin"
            else 0,
            "paths": [sdk_dir],
            "scripts": scripts,
        }
    )
    return _PRELUDE.format(payload=payload)


def narrow(current: tuple[str, ...] | None, requested: tuple[str, ...]) -> tuple[str, ...]:
    """The tool view of a run can only shrink: intersect with what the context already allows."""
    return requested if current is None else tuple(t for t in requested if t in current)


def stopped(code_hash: str, calls: list[SdkCall], why: str) -> CodeRunResult:
    return CodeRunResult(
        code_hash=code_hash, status=CodeRunStatus.LIMIT_EXCEEDED, calls=calls, error=why
    )


def _reply(r: ToolResult) -> str:
    return json.dumps({"outcome": r.outcome.value, "data": r.data, "error": r.error})


async def serve(
    tools: ToolPort,
    ctx: StepContext,
    proc: asyncio.subprocess.Process,
    code_hash: str,
    limits: Limits,
    calls: list[SdkCall],
) -> CodeRunResult:
    """Answer the process's SDK requests until it exits. `calls` is filled as the run goes, so a
    caller that cancels this coroutine (wall-clock limit) still holds every call made."""
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    result: str | None = None
    while line := await proc.stdout.readline():
        text = line.decode()
        if text.startswith(DONE):
            result = json.loads(text[len(DONE) :])
        elif text.startswith(REQ):
            if len(calls) >= limits.max_sdk_calls:
                return stopped(code_hash, calls, "SDK call limit")
            req: dict[str, Any] = json.loads(text[len(REQ) :])  # Any: JSON request
            site = ctx.model_copy(
                update={"call_site": CallSite(code_hash=code_hash, position=len(calls))}
            )
            outcome = await tools.call(site, req["tool"], req["args"])
            calls.append(
                SdkCall(position=len(calls), tool=req["tool"], args=req["args"], result=outcome)
            )
            proc.stdin.write((_reply(outcome) + "\n").encode())
            await proc.stdin.drain()
    code = await proc.wait()
    stderr = (await proc.stderr.read()).decode()[-500:]
    if code == 0:
        return CodeRunResult(
            code_hash=code_hash, status=CodeRunStatus.OK, calls=calls, result=result
        )
    if code in _EXIT_CPU or code in _EXIT_KILLED or "MemoryError" in stderr:
        return stopped(code_hash, calls, "cpu or memory limit")
    return CodeRunResult(
        code_hash=code_hash, status=CodeRunStatus.FAILED, calls=calls, error=stderr
    )
