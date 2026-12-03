"""Docker-only cases: what a subprocess cannot prove. Skipped when there is no daemon."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.support import make_ctx

from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryEventSink,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.sandbox import DockerSandbox, build_image
from harness.adapters.sandbox.docker_runner import create_args, exec_args
from harness.adapters.stub_gateway import StubGateway
from harness.domain.results import Limits
from harness.domain.types import CodeRunStatus

ROOT = Path(__file__).resolve().parents[3]
SDK = ["harness_sdk"]


def _permissive(code: str, modules: list[str], extra: frozenset[str]) -> None:
    """Skips the static check so runtime locks are tested on their own."""


def _box(checker=_permissive) -> DockerSandbox:  # type: ignore[no-untyped-def]
    gateway = StubGateway(
        MemoryArtifactStore(), MemoryToolCallLog(), SystemClock(), MemoryEventSink()
    )
    return DockerSandbox(gateway, checker=checker)


def test_container_is_created_locked_down() -> None:
    args = create_args("n", "img", Limits(memory_mb=128))
    for flag in ("--read-only", "--cap-drop", "--pids-limit", "--user"):
        assert flag in args
    assert args[args.index("--network") + 1] == "none"
    assert args[args.index("--memory") + 1] == "128m"
    assert "--tmpfs" in args and args[args.index("--tmpfs") + 1].startswith("/tmp:")


def test_step_exec_runs_in_tmp() -> None:
    assert exec_args("n", "prog")[:4] == ["exec", "-i", "-w", "/tmp"]


@pytest.mark.docker
async def test_network_is_blocked_at_runtime() -> None:
    await build_image(ROOT / "backend" / "harness_sdk", ROOT / "docker" / "sandbox" / "Dockerfile")
    code = (
        "import socket\nfrom harness_sdk import finish\n"
        "try:\n    socket.create_connection(('1.1.1.1', 80), timeout=2)\n    finish('connected')\n"
        "except OSError:\n    finish('blocked')\n"
    )
    box = _box()
    try:
        out = await box.run(make_ctx(run_id="net"), code, SDK, Limits(), ())
        assert out.status is CodeRunStatus.OK and out.result == "blocked"
    finally:
        await box.close_run("net")


@pytest.mark.docker
async def test_network_is_blocked_even_with_the_runtime_guard_removed() -> None:
    """A raw _socket skips the in-process guard; the container's --network none still stops it."""
    await build_image(ROOT / "backend" / "harness_sdk", ROOT / "docker" / "sandbox" / "Dockerfile")
    code = (
        "import _socket\nfrom harness_sdk import finish\n"
        "s = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)\ns.settimeout(2)\n"
        "try:\n    s.connect(('1.1.1.1', 80))\n    finish('connected')\n"
        "except OSError:\n    finish('blocked')\n"
    )
    box = _box()
    try:
        out = await box.run(make_ctx(run_id="net2"), code, SDK, Limits(), ())
        assert out.result == "blocked"
    finally:
        await box.close_run("net2")


@pytest.mark.docker
async def test_root_is_read_only_and_tmp_is_writable() -> None:
    await build_image(ROOT / "backend" / "harness_sdk", ROOT / "docker" / "sandbox" / "Dockerfile")
    code = (
        "from harness_sdk import finish\nres = []\n"
        "for path in ('/etc/x', '/opt/x', '/tmp/x'):\n"
        "    try:\n        open(path, 'w').close()\n        res.append('w')\n"
        "    except OSError:\n        res.append('ro')\n"
        "finish(','.join(res))\n"
    )
    box = _box()
    try:
        out = await box.run(make_ctx(run_id="ro"), code, SDK, Limits(), ())
        assert out.result == "ro,ro,w"
    finally:
        await box.close_run("ro")


@pytest.mark.docker
async def test_container_is_reused_within_a_run_and_removed_at_the_end() -> None:
    import subprocess

    await build_image(ROOT / "backend" / "harness_sdk", ROOT / "docker" / "sandbox" / "Dockerfile")
    box = _box(checker=_permissive)
    ctx = make_ctx(run_id="reuse")

    def count() -> int:
        out = subprocess.run(
            ["docker", "ps", "-aq", "--filter", "label=harness.sandbox"],
            capture_output=True, text=True, check=True,
        )  # fmt: skip
        return len(out.stdout.split())

    await box.cleanup_orphans()
    await box.run(ctx, "pass", SDK, Limits(), ())
    await box.run(ctx.model_copy(update={"step_id": "s2"}), "pass", SDK, Limits(), ())
    assert count() == 1
    await box.close_run("reuse")
    assert count() == 0


@pytest.mark.docker
async def test_cleanup_orphans_removes_containers_from_an_earlier_process() -> None:
    await build_image(ROOT / "backend" / "harness_sdk", ROOT / "docker" / "sandbox" / "Dockerfile")
    first = _box()
    await first.run(make_ctx(run_id="orphan"), "pass", SDK, Limits(), ())
    second = _box()  # a new process knows nothing of the first one's containers
    assert await second.cleanup_orphans() >= 1
    assert await second.cleanup_orphans() == 0
