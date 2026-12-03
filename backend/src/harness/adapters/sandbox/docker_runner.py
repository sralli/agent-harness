"""Docker sandbox (architecture section 6): the real boundary.

One container per run, created on the run's first code step and reused by later steps, removed by
`close_run` and by `cleanup_orphans` on boot. The container has no network, a read-only root, a
tmpfs /tmp, and CPU, memory and process limits. Each step is a `docker exec` whose attached stdio
carries the bridge protocol; with no network that stream is the only way in or out. The wall-clock
limit removes the container (a killed `docker exec` would leave the code running inside).
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from pathlib import Path

from harness.adapters.sandbox.checker import Checker, check_code, check_scripts, script_modules
from harness.adapters.sandbox.prelude import build_prelude
from harness.domain.context import StepContext
from harness.domain.errors import CodeRunFailed, SandboxViolation
from harness.domain.results import CodeRunResult, Limits
from harness.domain.types import CodeRunStatus
from harness.ports import ToolPort
from harness.sdk_runtime import bridge

LABEL = "harness.sandbox"
IMAGE = "harness-sandbox:latest"
SDK_DIR = "/opt"  # the image holds harness_sdk at /opt/harness_sdk
_NAME_SAFE = re.compile(r"[^a-zA-Z0-9_.-]")


def container_name(run_id: str) -> str:
    digest = hashlib.sha256(run_id.encode()).hexdigest()[:8]
    return f"harness-sbx-{_NAME_SAFE.sub('_', run_id)[:40]}-{digest}"


def create_args(name: str, image: str, limits: Limits) -> list[str]:
    """`docker run` arguments for a locked container that idles until stepped into."""
    return [
        "run", "--detach", "--name", name, "--label", f"{LABEL}=1",
        "--network", "none",
        "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",  # noqa: S108
        "--memory", f"{limits.memory_mb}m", "--memory-swap", f"{limits.memory_mb}m",
        "--cpus", "1", "--pids-limit", "64",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", "65534:65534",
        image, "sleep", "infinity",
    ]  # fmt: skip


def exec_args(name: str, program: str) -> list[str]:
    return ["exec", "-i", "-w", "/tmp", name, "python", "-I", "-c", program]  # noqa: S108


class DockerSandbox:
    def __init__(
        self,
        tools: ToolPort,
        image: str = IMAGE,
        checker: Checker = check_code,
        runtime_guard: bool = True,  # False only in tests that prove the container's own locks
    ) -> None:
        self._tools = tools
        self._image = image
        self._check = checker
        self._runtime_guard = runtime_guard
        self._containers: dict[str, str] = {}  # run_id -> container name
        self._locks: dict[str, asyncio.Lock] = {}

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
        name = await self._container_for(ctx.run_id, limits)
        view = ctx.model_copy(
            update={"allowed_tools": bridge.narrow(ctx.allowed_tools, allowed_tools)}
        )
        program = build_prelude(
            code,
            limits,
            SDK_DIR,
            skill_scripts_dir,
            cap_address_space=False,
            runtime_guard=self._runtime_guard,
        )
        proc = await asyncio.create_subprocess_exec(
            "docker",
            *exec_args(name, program),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        async def remove_container() -> None:
            await self._remove(ctx.run_id)  # the code may still run inside; end it

        return await bridge.drive(self._tools, view, proc, code_hash, limits, remove_container)

    async def close_run(self, run_id: str) -> None:
        await self._remove(run_id)

    async def cleanup_orphans(self) -> int:
        """Remove every sandbox container left by an earlier process. Returns how many."""
        code, out, err = await _docker("ps", "-aq", "--filter", f"label={LABEL}")
        if code != 0:
            raise CodeRunFailed(f"docker ps failed: {err.strip()}")
        ids = out.split()
        if ids:
            code, _, err = await _docker("rm", "-f", *ids)
            if code != 0:
                raise CodeRunFailed(f"could not remove sandbox containers: {err.strip()}")
        self._containers.clear()
        return len(ids)

    async def _container_for(self, run_id: str, limits: Limits) -> str:
        lock = self._locks.setdefault(run_id, asyncio.Lock())
        async with lock:
            if run_id not in self._containers:
                name = container_name(run_id)
                # Best effort on purpose: usually nothing to remove, so a failure here is expected;
                # a real problem shows up as the create below failing.
                await _docker("rm", "-f", name)
                code, _, err = await _docker(*create_args(name, self._image, limits))
                if code != 0:
                    raise CodeRunFailed(f"could not start the sandbox container: {err.strip()}")
                self._containers[run_id] = name
            return self._containers[run_id]

    async def _remove(self, run_id: str) -> None:
        name = self._containers.pop(run_id, None)
        self._locks.pop(run_id, None)
        if name is None:
            return
        code, _, err = await _docker("rm", "-f", name)
        if code != 0:
            self._containers[run_id] = name  # still there: keep tracking it
            raise CodeRunFailed(f"could not remove sandbox container {name}: {err.strip()}")


async def _docker(*args: str) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        "docker", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await proc.communicate()
    return proc.returncode or 0, out.decode(), err.decode()


async def build_image(sdk_dir: Path, dockerfile: Path, image: str = IMAGE) -> None:
    """Build the sandbox image from `docker/sandbox/` plus the SDK package. Raises CodeRunFailed."""
    import shutil
    import tempfile

    with tempfile.TemporaryDirectory() as ctx:
        shutil.copytree(
            sdk_dir, Path(ctx) / "harness_sdk", ignore=shutil.ignore_patterns("__pycache__")
        )
        shutil.copy(dockerfile, Path(ctx) / "Dockerfile")
        code, _, err = await _docker("build", "-t", image, ctx)
    if code != 0:
        raise CodeRunFailed(f"docker build failed: {err.strip()[-500:]}")
