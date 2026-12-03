"""Server side of the code-mode bridge: serves the SDK stub's calls to the ToolPort.

The code side is `harness_sdk.client`: it writes a request line on stdout and reads the reply on
stdin. This side reads those lines from the sandbox process (a local subprocess, or `docker exec`
into the run's container; this module does not know which) and turns each into a ToolPort call
carrying the StepContext with the call position.

Nothing the code does may make `run` raise: a malformed line, an oversized line, bad UTF-8, a
stderr flood or a hang all end as a CodeRunResult (FAILED or LIMIT_EXCEEDED) that keeps the calls
made so far.
"""

from __future__ import annotations

import asyncio
import json
import signal
from collections.abc import Awaitable, Callable
from typing import Any

from harness.domain.context import CallSite, StepContext
from harness.domain.errors import CodeRunFailed
from harness.domain.results import CodeRunResult, Limits, SdkCall, ToolResult
from harness.domain.types import CodeRunStatus
from harness.ports import ToolPort

REQ = "\x00SDK "
DONE = "\x00DONE "
STDERR_KEEP = 2000  # bytes of stderr tail kept for the error message; the rest is discarded
_EXIT_CPU = {-signal.SIGXCPU, 128 + signal.SIGXCPU}  # killed by the CPU rlimit (local, docker)
_EXIT_KILLED = {-signal.SIGKILL, 128 + signal.SIGKILL}  # kernel OOM kill (local, docker)


class ProtocolError(CodeRunFailed):
    """The code wrote something that is not a valid bridge line."""


def narrow(current: tuple[str, ...] | None, requested: tuple[str, ...]) -> tuple[str, ...]:
    """The tool view of a run can only shrink: intersect with what the context already allows."""
    return requested if current is None else tuple(t for t in requested if t in current)


def stopped(code_hash: str, calls: list[SdkCall], why: str) -> CodeRunResult:
    return CodeRunResult(
        code_hash=code_hash, status=CodeRunStatus.LIMIT_EXCEEDED, calls=calls, error=why
    )


def _failed(code_hash: str, calls: list[SdkCall], why: str) -> CodeRunResult:
    return CodeRunResult(code_hash=code_hash, status=CodeRunStatus.FAILED, calls=calls, error=why)


def _reply(r: ToolResult) -> str:
    return json.dumps({"outcome": r.outcome.value, "data": r.data, "error": r.error})


def _parse_request(text: str) -> tuple[str, dict[str, Any]]:  # Any: JSON args
    try:
        req = json.loads(text[len(REQ) :])
        tool, args = req["tool"], req["args"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ProtocolError(f"malformed SDK request: {type(exc).__name__}") from exc
    if not isinstance(tool, str) or not isinstance(args, dict):
        raise ProtocolError("malformed SDK request: wrong types")
    return tool, args  # pyright: ignore[reportUnknownVariableType]


async def _drain(stream: asyncio.StreamReader) -> bytes:
    """Read stderr to EOF so the child never blocks on a full pipe; keep only the tail."""
    tail = b""
    while chunk := await stream.read(65536):
        tail = (tail + chunk)[-STDERR_KEEP:]
    return tail


async def _readline(stream: asyncio.StreamReader) -> bytes:
    try:
        return await stream.readline()
    except ValueError as exc:  # a line longer than the stream limit
        raise ProtocolError("output line too long") from exc


async def _write(stream: asyncio.StreamWriter, text: str) -> None:
    try:
        stream.write(text.encode())
        await stream.drain()
    except OSError as exc:  # the code closed its end
        raise ProtocolError("code stopped reading replies") from exc


async def _serve(
    tools: ToolPort,
    ctx: StepContext,
    proc: asyncio.subprocess.Process,
    code_hash: str,
    limits: Limits,
    calls: list[SdkCall],
    stderr: asyncio.Task[bytes],
) -> CodeRunResult:
    assert proc.stdin is not None and proc.stdout is not None
    result: str | None = None
    while line := await _readline(proc.stdout):
        text = line.decode("utf-8", errors="replace")
        if text.startswith(DONE):
            try:
                result = str(json.loads(text[len(DONE) :]))
            except ValueError as exc:
                raise ProtocolError("malformed result line") from exc
        elif text.startswith(REQ):
            if len(calls) >= limits.max_sdk_calls:
                return stopped(code_hash, calls, "SDK call limit")
            tool, args = _parse_request(text)
            site = ctx.model_copy(
                update={"call_site": CallSite(code_hash=code_hash, position=len(calls))}
            )
            outcome = await tools.call(site, tool, args)
            calls.append(SdkCall(position=len(calls), tool=tool, args=args, result=outcome))
            await _write(proc.stdin, _reply(outcome) + "\n")
    code = await proc.wait()
    tail = (await stderr).decode("utf-8", errors="replace")
    if code == 0:
        return CodeRunResult(
            code_hash=code_hash, status=CodeRunStatus.OK, calls=calls, result=result
        )
    if code in _EXIT_CPU or code in _EXIT_KILLED or "MemoryError" in tail:
        return stopped(code_hash, calls, "cpu or memory limit")
    return _failed(code_hash, calls, tail)


async def drive(
    tools: ToolPort,
    ctx: StepContext,
    proc: asyncio.subprocess.Process,
    code_hash: str,
    limits: Limits,
    on_limit: Callable[[], Awaitable[None]],
) -> CodeRunResult:
    """Serve one process to its end. Never raises for what the code does.

    `on_limit` ends whatever the wall-clock limit cannot reach by killing the local process
    (the Docker runner removes the container there).
    """
    assert proc.stderr is not None
    calls: list[SdkCall] = []
    stderr = asyncio.create_task(_drain(proc.stderr))
    try:
        return await asyncio.wait_for(
            _serve(tools, ctx, proc, code_hash, limits, calls, stderr), limits.wall_seconds
        )
    except TimeoutError:
        await on_limit()
        return stopped(code_hash, calls, "wall-clock limit")
    except ProtocolError as exc:  # what the code wrote; tool door errors are not caught here
        return _failed(code_hash, calls, f"bridge error: {exc}")
    finally:
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        stderr.cancel()
        await asyncio.gather(stderr, return_exceptions=True)
