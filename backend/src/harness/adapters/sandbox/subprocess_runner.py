"""Locked subprocess sandbox: the fallback when Docker is unavailable (architecture section 6).

Same SandboxPort as the Docker runner. Fresh interpreter in isolated mode, empty environment,
temp working directory, CPU and address-space limits, wall-clock timeout, sockets disabled at
runtime. It stops accidental misuse, not hostile code: it is NOT a security boundary.
The real sandbox is Docker, and the README must say so.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import signal
import sys
import tempfile
from pathlib import Path

from harness.adapters.sandbox.checker import Checker, check_code, check_scripts, script_modules
from harness.adapters.sandbox.prelude import build_prelude
from harness.domain.context import StepContext
from harness.domain.errors import SandboxViolation
from harness.domain.results import CodeRunResult, Limits
from harness.domain.types import CodeRunStatus
from harness.ports import ToolPort
from harness.sdk_runtime import bridge

_BACKEND = Path(__file__).resolve().parents[4]  # backend/, which holds harness_sdk/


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
                start_new_session=True,  # own process group, so a child cannot outlive the run
            )
            self._procs.setdefault(ctx.run_id, set()).add(proc)

            async def end_group() -> None:
                _kill_group(proc)

            try:
                return await bridge.drive(self._tools, view, proc, code_hash, limits, end_group)
            finally:
                _kill_group(proc)
                self._procs.get(ctx.run_id, set()).discard(proc)

    async def close_run(self, run_id: str) -> None:
        for proc in list(self._procs.pop(run_id, ())):
            _kill_group(proc)

    async def cleanup_orphans(self) -> int:
        return 0  # a subprocess dies with its parent; nothing outlives a restart


def _kill_group(proc: asyncio.subprocess.Process) -> None:
    """Kill the child and anything it started."""
    with contextlib.suppress(ProcessLookupError):  # already gone
        os.killpg(proc.pid, signal.SIGKILL)
