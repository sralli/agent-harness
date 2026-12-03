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
import sys
import tempfile
from pathlib import Path
from typing import Any

from harness.domain.context import StepContext
from harness.domain.errors import LimitExceeded, SandboxViolation
from harness.domain.results import CodeRunResult, Limits, SdkCall, ToolResult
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

    async def run(
        self, ctx: StepContext, code: str, sdk_modules: list[str], limits: Limits
    ) -> CodeRunResult:
        check_code(code, sdk_modules)
        code_hash = hashlib.sha256(code.encode()).hexdigest()
        with tempfile.TemporaryDirectory() as cwd:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-c",
                _bootstrap(code),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
                env={},
                preexec_fn=lambda: _limit_resources(limits),  # noqa: PLW1509
            )
            try:
                return await asyncio.wait_for(
                    self._serve(ctx, proc, code_hash, limits), limits.wall_seconds
                )
            except TimeoutError as exc:
                raise LimitExceeded("wall-clock limit") from exc
            finally:
                if proc.returncode is None:
                    proc.kill()
                await proc.wait()

    async def _serve(
        self, ctx: StepContext, proc: asyncio.subprocess.Process, code_hash: str, limits: Limits
    ) -> CodeRunResult:
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
        calls: list[SdkCall] = []
        result: str | None = None
        while line := await proc.stdout.readline():
            text = line.decode()
            if text.startswith(_DONE):
                result = json.loads(text[len(_DONE) :])
            elif text.startswith(_REQ):
                if len(calls) >= limits.max_sdk_calls:
                    raise LimitExceeded("SDK call limit")
                req: dict[str, Any] = json.loads(text[len(_REQ) :])  # Any: JSON request
                tool_result = await self._tools.call(ctx, req["tool"], req["args"])
                calls.append(
                    SdkCall(
                        position=len(calls), tool=req["tool"], args=req["args"], result=tool_result
                    )
                )
                proc.stdin.write((_reply(tool_result) + "\n").encode())
                await proc.stdin.drain()
        code = await proc.wait()
        error = None if code == 0 else (await proc.stderr.read()).decode()[-500:]
        return CodeRunResult(
            code_hash=code_hash, ok=code == 0, calls=calls, result=result, error=error
        )


def _reply(r: ToolResult) -> str:
    return json.dumps({"ok": r.ok, "data": r.data, "error": r.error})


def _bootstrap(code: str) -> str:
    return (
        f"import sys; sys.path.insert(0, {str(_SDK_DIR)!r}); "
        f"exec(compile({code!r}, '<sandbox>', 'exec'), {{'__name__': '__main__'}})"
    )
