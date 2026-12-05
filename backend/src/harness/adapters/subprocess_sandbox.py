"""Locked subprocess sandbox: the fallback when Docker is unavailable (architecture section 6).

Same SandboxPort as the Docker sandbox. Code is checked before running (imports allow-list, no
exec/eval/open), then runs in a fresh interpreter with a cleared environment, a temp working
directory, CPU and memory limits and a wall-clock timeout. SDK calls go to the ToolPort.
It is NOT a security boundary against hostile code; the real sandbox is Docker.
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import resource
import signal
import sys
import tempfile
from pathlib import Path
from typing import Any

from harness.domain.context import CallSite, StepContext
from harness.domain.errors import SandboxViolation
from harness.domain.results import CodeRunResult, Limits, SdkCall, ToolResult
from harness.domain.types import CodeRunStatus
from harness.ports import ToolPort

_REQ = "\x00SDK "
_DONE = "\x00DONE "
_ALLOWED_STDLIB = frozenset(
    {"json", "math", "re", "datetime", "hashlib", "collections", "typing", "dataclasses"}
    | {"itertools", "functools", "textwrap", "decimal", "statistics"}
)
_BANNED_CALLS = frozenset({"eval", "exec", "compile", "open", "__import__", "input"})
_SDK_DIR = Path(__file__).resolve().parents[3]  # backend/, which holds harness_sdk/


def check_code(code: str, sdk_modules: list[str]) -> None:
    """Raise SandboxViolation unless the code only uses allowed imports and calls."""
    allowed = [*sdk_modules, *_ALLOWED_STDLIB]
    for node in ast.walk(ast.parse(code)):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for name in names:
            if not any(name == m or name.startswith(m + ".") for m in allowed):
                raise SandboxViolation(f"import not allowed: {name}")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _BANNED_CALLS
        ):
            raise SandboxViolation(f"call not allowed: {node.func.id}")


def _limit_resources(limits: Limits) -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (limits.cpu_seconds, limits.cpu_seconds))
    if sys.platform == "darwin":
        return  # macOS rejects RLIMIT_AS; CPU and wall-clock limits still apply
    mem = limits.memory_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (mem, mem))


class SubprocessSandbox:
    def __init__(self, tools: ToolPort) -> None:
        self._tools = tools
        self._procs: dict[str, set[asyncio.subprocess.Process]] = {}

    async def run(
        self,
        ctx: StepContext,
        code: str,
        sdk_modules: list[str],
        limits: Limits,
        allowed_tools: tuple[str, ...],
        skill_scripts_dir: Path | None = None,
    ) -> CodeRunResult:
        code_hash = hashlib.sha256(code.encode()).hexdigest()
        try:
            check_code(code, sdk_modules)
        except (SandboxViolation, SyntaxError) as exc:
            return CodeRunResult(
                code_hash=code_hash, status=CodeRunStatus.REJECTED, calls=[], error=str(exc)
            )
        calls: list[SdkCall] = []
        with tempfile.TemporaryDirectory() as cwd:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-c",
                _bootstrap(code, skill_scripts_dir),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
                env={},
                preexec_fn=lambda: _limit_resources(limits),  # noqa: PLW1509
            )
            self._procs.setdefault(ctx.run_id, set()).add(proc)
            site = ctx.model_copy(
                update={"allowed_tools": _narrow(ctx.allowed_tools, allowed_tools)}
            )
            try:
                return await asyncio.wait_for(
                    self._serve(site, proc, code_hash, limits, calls), limits.wall_seconds
                )
            except TimeoutError:
                return _stopped(code_hash, calls, "wall-clock limit")
            finally:
                if proc.returncode is None:
                    proc.kill()
                await proc.wait()
                self._procs[ctx.run_id].discard(proc)

    async def close_run(self, run_id: str) -> None:
        for proc in list(self._procs.get(run_id, ())):
            if proc.returncode is None:
                proc.kill()

    async def cleanup_orphans(self) -> int:
        return 0  # a subprocess dies with its parent; nothing outlives a restart

    async def _serve(
        self,
        ctx: StepContext,
        proc: asyncio.subprocess.Process,
        code_hash: str,
        limits: Limits,
        calls: list[SdkCall],
    ) -> CodeRunResult:
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
        result: str | None = None
        while line := await proc.stdout.readline():
            text = line.decode()
            if text.startswith(_DONE):
                result = json.loads(text[len(_DONE) :])
            elif text.startswith(_REQ):
                if len(calls) >= limits.max_sdk_calls:
                    return _stopped(code_hash, calls, "SDK call limit")
                req: dict[str, Any] = json.loads(text[len(_REQ) :])  # Any: JSON request
                site = ctx.model_copy(
                    update={"call_site": CallSite(code_hash=code_hash, position=len(calls))}
                )
                tool_result = await self._tools.call(site, req["tool"], req["args"])
                calls.append(
                    SdkCall(
                        position=len(calls), tool=req["tool"], args=req["args"], result=tool_result
                    )
                )
                proc.stdin.write((_reply(tool_result) + "\n").encode())
                await proc.stdin.drain()
        code = await proc.wait()
        # the folder the repo sits in never reaches the model: the same run gives the same inputs
        # wherever it is checked out, and a replay matches
        stderr = (await proc.stderr.read()).decode().replace(f"{_SDK_DIR}/", "backend/")[-500:]
        if code == 0:
            return CodeRunResult(
                code_hash=code_hash, status=CodeRunStatus.OK, calls=calls, result=result
            )
        if code == -signal.SIGXCPU or "MemoryError" in stderr:
            return _stopped(code_hash, calls, "cpu or memory limit")
        return CodeRunResult(
            code_hash=code_hash, status=CodeRunStatus.FAILED, calls=calls, error=stderr
        )


def _narrow(current: tuple[str, ...] | None, requested: tuple[str, ...]) -> tuple[str, ...]:
    """The tool view of a run can only shrink: intersect with what the context already allows."""
    return requested if current is None else tuple(t for t in requested if t in current)


def _stopped(code_hash: str, calls: list[SdkCall], why: str) -> CodeRunResult:
    return CodeRunResult(
        code_hash=code_hash, status=CodeRunStatus.LIMIT_EXCEEDED, calls=calls, error=why
    )


def _reply(r: ToolResult) -> str:
    return json.dumps({"outcome": r.outcome.value, "data": r.data, "error": r.error})


def _bootstrap(code: str, scripts: Path | None) -> str:
    paths = [str(_SDK_DIR), *([str(scripts)] if scripts else [])]
    return (
        f"import sys; sys.path[:0] = {paths!r}; "
        f"exec(compile({code!r}, '<sandbox>', 'exec'), {{'__name__': '__main__'}})"
    )
