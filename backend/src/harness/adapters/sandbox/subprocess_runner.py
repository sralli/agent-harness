"""Locked subprocess sandbox: the fallback when Docker is unavailable (architecture section 6).

Same SandboxPort as the Docker runner. Fresh interpreter in isolated mode, empty environment,
temp working directory, CPU and address-space limits, wall-clock timeout, sockets disabled at
runtime. It is NOT a security boundary against hostile code; the real sandbox is Docker.
"""

from __future__ import annotations

import asyncio
import hashlib
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from harness.adapters.sandbox.checker import check_code, check_scripts, script_modules
from harness.adapters.sandbox.prelude import build_prelude
from harness.domain.context import StepContext
from harness.domain.errors import SandboxViolation
from harness.domain.results import CodeRunResult, Limits
from harness.domain.types import CodeRunStatus
from harness.ports import ToolPort
from harness.sdk_runtime import bridge

_BACKEND = Path(__file__).resolve().parents[4]  # backend/, which holds harness_sdk/

Checker = Callable[[str, list[str], frozenset[str]], None]


class SubprocessSandbox:
    def __init__(self, tools: ToolPort, checker: Checker = check_code) -> None:
        self._tools = tools
        self._check = checker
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
            self._check(code, sdk_modules, script_modules(skill_scripts_dir))
            check_scripts(skill_scripts_dir, sdk_modules)
        except SandboxViolation as exc:
            return CodeRunResult(
                code_hash=code_hash, status=CodeRunStatus.REJECTED, calls=[], error=str(exc)
            )
        view = ctx.model_copy(
            update={"allowed_tools": bridge.narrow(ctx.allowed_tools, allowed_tools)}
        )
        program = build_prelude(
            code, limits, str(_BACKEND), skill_scripts_dir, cap_address_space=True
        )
        with tempfile.TemporaryDirectory() as cwd:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-c",
                program,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
                env={},
            )
            self._procs.setdefault(ctx.run_id, set()).add(proc)
            try:
                return await bridge.drive(self._tools, view, proc, code_hash, limits, _noop)
            finally:
                self._procs[ctx.run_id].discard(proc)

    async def close_run(self, run_id: str) -> None:
        for proc in list(self._procs.pop(run_id, ())):
            if proc.returncode is None:
                proc.kill()

    async def cleanup_orphans(self) -> int:
        return 0  # a subprocess dies with its parent; nothing outlives a restart


async def _noop() -> None:
    """Nothing beyond killing the process is needed when the wall-clock limit hits."""
