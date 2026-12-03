"""One SandboxPort contract suite, run against both adapters.

The subprocess adapter runs everywhere. The Docker adapter runs only where a daemon exists (the
`docker` marker); the owner runs it on a machine with Docker before merge.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from tests.support import ALICE, make_ctx

from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryCodeRunStore,
    MemoryEventSink,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.sandbox import DockerSandbox, RecordingSandbox, SubprocessSandbox, build_image
from harness.adapters.stub_gateway import StubGateway
from harness.domain.context import StepContext
from harness.domain.results import Limits, ToolResult
from harness.domain.types import CodeRunStatus, ToolOutcome
from harness.ports import SandboxPort

ROOT = Path(__file__).resolve().parents[3]
SDK = ["harness_sdk"]
SAVE = ("artifacts.save",)
CTX = make_ctx()
SAVE_CODE = (
    "from harness_sdk import artifacts, finish\n"
    "r = artifacts.save('k', 'c')\nfinish(r['artifact_id'])"
)


class Rig:
    def __init__(self, sandbox: SandboxPort, log: MemoryToolCallLog) -> None:
        self.sandbox = sandbox
        self.log = log


@pytest.fixture(scope="session")
def docker_image() -> str:
    """Build the sandbox image once per session.

    Sync on purpose: it is requested from inside a running test loop, so the build runs on its
    own loop in a worker thread (an async session fixture would need a session-scoped loop).
    """
    build = build_image(
        ROOT / "backend" / "harness_sdk", ROOT / "docker" / "sandbox" / "Dockerfile"
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(asyncio.run, build).result()
    return "harness-sandbox:latest"


@pytest.fixture(
    params=["subprocess", pytest.param("docker", marks=pytest.mark.docker)],
)
async def rig(request: pytest.FixtureRequest) -> AsyncIterator[Rig]:
    log = MemoryToolCallLog()
    gateway = StubGateway(MemoryArtifactStore(), log, SystemClock(), MemoryEventSink())
    sandbox: SandboxPort
    if request.param == "docker":
        image: str = request.getfixturevalue("docker_image")
        sandbox = DockerSandbox(gateway, image)
    else:
        sandbox = SubprocessSandbox(gateway)
    yield Rig(sandbox, log)
    await sandbox.close_run(CTX.run_id)


@pytest.mark.parametrize(
    "code",
    [
        "import socket",
        "import urllib.request\nurllib.request.urlopen('http://example.com')",
        "import subprocess",
        "import threading",
        "import asyncio",
        "import os",
        "from os import path",
        "exec('1')",
        "open('/etc/passwd')",
        "__import__('os')",
        "async def f():\n    pass",
        "def (",
        "o = open\no('/etc/hostname').read()",
        "b = __builtins__ if isinstance(__builtins__, dict) else __builtins__.__dict__\n"
        "b['__im'+'port__']('os').popen('id').read()",
        "import dataclasses\ndataclasses.sys.modules['os'].popen('echo pwned').read()",
        "().__class__.__mro__[1].__subclasses__()",
        "import typing\ntyping.sys",
        "getattr(__import__, 'x')",
        "from dataclasses import sys",
        "f = eval",
        "def gen():\n    yield g.gi_frame.f_back\ng = gen()\nf = next(g)\nG = f.f_back.f_globals",
        "import collections\ncollections._sys._getframe(0)",
        "import json as j\nj._default_encoder",
        "import typing\nA = typing.operator.attrgetter\nS = A('sys')(typing)",
        "from collections import _sys",
        "import re\nr = re\nr._compiler",
        "import collections as c\nm = c\nm._sys.getrecursionlimit()",
        "match 1:\n    case object(_sys=s):\n        pass",
        "try:\n    1 / 0\nexcept ZeroDivisionError as e:\n    e.__traceback__.tb_frame",
        "import gc\ngc.get_objects()",
        "import collections as self\nx = self._sys",
        "import collections\ndef f(self):\n    return self._sys\ns = f(collections)",
        "import json as j\nj.get_objects",
        "import typing\ndef f(x: \"__import__('builtins').exec('1')\"):\n    pass\n"
        "typing.get_type_hints(f)",
        "from typing import get_type_hints",
        "import dataclasses\ndataclasses.types",
        "import dataclasses\ndataclasses.functools",
        "import typing\ntyping.contextlib",
        "import re\nre.enum",
        "import statistics\nstatistics.random",
        "import json\njson.decoder",
        "import json\nm = json\nm.loads('1')",
        "import collections\nself = collections\nself._sys.version",
        "import collections.abc",
        "from collections import abc",
        "from json import *",
        "import functools, typing\ndef w():\n    pass\n"
        "functools.update_wrapper(w, typing.get_origin, (), ('__globals__',))",
        "import functools\nT = 'int'\n@functools.singledispatch\ndef f(x):\n    pass\n"
        "@f.register\ndef g(x: T):\n    pass",
        "import functools\n@functools.wraps(len)\ndef g():\n    pass",
        "from harness_sdk.gates import BaseModel\nT = 'int'\nclass M(BaseModel):\n    x: T",
        "import typing\nX = typing.Optional['int']",
        "d = {'__annotations__': {}}",
        "import json as j\nj.loads('1')",
        "import dataclasses\nK = '_' + '_annotations__'\nN = 'a,__import__(1)'\n"
        "X = type('X', (), {K: {N: int}, 'a': 0})\n"
        "X = dataclasses.dataclass(X, init=False, repr=False)\nX() == X()",
        "T = type\nX = T('X', (), {})",
        "class A:\n    pass\nB = type(A.__name__, (A,), {})",
        "import functools\n@functools.singledispatch\ndef f(x):\n    pass\n"
        "@f.register\ndef g(x: \"__import__('gc')\"):\n    pass",
        'from harness_sdk.gates import BaseModel\nclass M(BaseModel):\n    x: "int"',
        "def f() -> 'int':\n    pass",
        "x: list['int'] = []",
        "from harness_sdk.client import json as j\nm = j\nj.decoder",
        "from harness_sdk.client import sys as s",
        "class A:\n    def f(self):\n        def g(self):\n            return self._sys\n"
        "        return g",
        "import dataclasses\ndataclasses.make_dataclass('X', [])",
        "class A:\n    pass\nA.x.get_objects()",
    ],
)
async def test_forbidden_code_is_rejected_before_running(rig: Rig, code: str) -> None:
    out = await rig.sandbox.run(CTX, code, SDK, Limits(), SAVE)
    assert out.status is CodeRunStatus.REJECTED and out.calls == [] and out.error


async def test_sdk_call_runs_through_the_door_with_the_step_id(rig: Rig) -> None:
    out = await rig.sandbox.run(CTX, SAVE_CODE, SDK, Limits(), SAVE)
    assert out.status is CodeRunStatus.OK and out.result
    logged = await rig.log.list_for_run(ALICE, CTX.run_id)
    assert [(r.tool, r.step_id, r.position, r.code_hash) for r in logged] == [
        ("artifacts.save", CTX.step_id, 0, out.code_hash)
    ]


async def test_every_call_is_logged_in_order(rig: Rig) -> None:
    code = "from harness_sdk import artifacts\nfor i in range(3):\n    artifacts.save('k', str(i))"
    out = await rig.sandbox.run(CTX, code, SDK, Limits(), SAVE)
    assert [c.position for c in out.calls] == [0, 1, 2]
    logged = await rig.log.list_for_run(ALICE, CTX.run_id)
    assert sorted(r.position or 0 for r in logged) == [0, 1, 2]
    assert {r.step_id for r in logged} == {CTX.step_id}


async def test_tool_outside_the_runs_tool_view_is_denied(rig: Rig) -> None:
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')"
    out = await rig.sandbox.run(CTX, code, SDK, Limits(), ())
    assert out.status is CodeRunStatus.FAILED
    assert out.calls[0].result.outcome is ToolOutcome.DENIED


async def test_read_only_step_cannot_write(rig: Rig) -> None:
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')"
    out = await rig.sandbox.run(make_ctx(read_only=True), code, SDK, Limits(), SAVE)
    assert out.calls[0].result.outcome is ToolOutcome.DENIED


async def test_code_that_raises_fails_with_its_calls_kept(rig: Rig) -> None:
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')\nraise ValueError('x')"
    out = await rig.sandbox.run(CTX, code, SDK, Limits(), SAVE)
    assert (
        out.status is CodeRunStatus.FAILED
        and len(out.calls) == 1
        and "ValueError" in str(out.error)
    )


async def test_wall_clock_limit_gives_a_partial_result(rig: Rig) -> None:
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')\nwhile True:\n    pass"
    out = await rig.sandbox.run(CTX, code, SDK, Limits(wall_seconds=3, cpu_seconds=30), SAVE)
    assert out.status is CodeRunStatus.LIMIT_EXCEEDED
    assert len(out.calls) == 1  # the call made before the limit is kept


async def test_cpu_limit_gives_a_partial_result(rig: Rig) -> None:
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')\nwhile True:\n    pass"
    out = await rig.sandbox.run(CTX, code, SDK, Limits(wall_seconds=20, cpu_seconds=1), SAVE)
    assert out.status is CodeRunStatus.LIMIT_EXCEEDED and len(out.calls) == 1


async def test_sdk_call_limit_gives_a_partial_result(rig: Rig) -> None:
    code = "from harness_sdk import artifacts\nfor i in range(5):\n    artifacts.save('k', str(i))"
    out = await rig.sandbox.run(CTX, code, SDK, Limits(max_sdk_calls=2), SAVE)
    assert out.status is CodeRunStatus.LIMIT_EXCEEDED and len(out.calls) == 2


@pytest.mark.skipif(
    sys.platform == "darwin",
    reason="macOS ignores RLIMIT_AS; holds on Linux and in Docker",
)
async def test_memory_limit_gives_a_partial_result(rig: Rig) -> None:
    code = "x = bytearray(2 * 1024 * 1024 * 1024)"
    out = await rig.sandbox.run(CTX, code, SDK, Limits(memory_mb=128), SAVE)
    assert out.status is CodeRunStatus.LIMIT_EXCEEDED


async def test_skill_scripts_are_importable(rig: Rig, tmp_path: Path) -> None:
    (tmp_path / "helper.py").write_text("def double(n):\n    return n * 2\n")
    code = "from helper import double\nfrom harness_sdk import finish\nfinish(str(double(21)))"
    out = await rig.sandbox.run(CTX, code, SDK, Limits(), (), tmp_path)
    assert out.status is CodeRunStatus.OK and out.result == "42"


async def test_skill_script_with_a_forbidden_import_is_rejected(rig: Rig, tmp_path: Path) -> None:
    (tmp_path / "helper.py").write_text("import socket\n")
    out = await rig.sandbox.run(CTX, "import helper", SDK, Limits(), (), tmp_path)
    assert out.status is CodeRunStatus.REJECTED


async def test_close_run_and_cleanup_are_safe_when_idle(rig: Rig) -> None:
    await rig.sandbox.close_run("nothing")
    assert await rig.sandbox.cleanup_orphans() >= 0


async def test_runs_are_saved_to_code_runs() -> None:
    log, store = MemoryToolCallLog(), MemoryCodeRunStore()
    gateway = StubGateway(MemoryArtifactStore(), log, SystemClock(), MemoryEventSink())
    box = RecordingSandbox(SubprocessSandbox(gateway), store, SystemClock())
    ok = await box.run(CTX, SAVE_CODE, SDK, Limits(), SAVE)
    bad = await box.run(make_ctx(step_id="s2"), "import socket", SDK, Limits(), SAVE)
    saved = await store.get(ALICE, CTX.step_id, ok.code_hash)
    assert saved and saved.code == SAVE_CODE and saved.status is CodeRunStatus.OK
    assert saved.result == ok.result and saved.calls[0]["tool"] == "artifacts.save"
    rejected = await store.get(ALICE, "s2", bad.code_hash)
    assert rejected and rejected.status is CodeRunStatus.REJECTED and rejected.error


# Runtime lock: code that gets past the static check still cannot do harm. These run the code
# through the unchecked path so only the audit hook (or the container) stands in the way.
def _unchecked(code: str, modules: list[str], extra: frozenset[str]) -> None:
    return None


ESCAPES = [
    "import socket\nsocket.create_connection(('1.1.1.1', 80), timeout=1)",
    "import _socket\ns = _socket.socket()\ns.settimeout(1)\ns.connect(('1.1.1.1', 80))",
    "import os\nos.popen('id').read()",
    "import os\nos.system('id')",
    "import subprocess\nsubprocess.run(['id'])",
    "x = open('/etc/hostname').read()",
    "import os\nos.listdir('/home')",
    "open('/tmp/x', 'w').write('x')",
    "import _thread\n_thread.start_new_thread(lambda: None, ())",
]


@pytest.mark.parametrize("code", ESCAPES)
async def test_runtime_lock_stops_code_that_skips_the_static_check(code: str) -> None:
    gateway = StubGateway(
        MemoryArtifactStore(), MemoryToolCallLog(), SystemClock(), MemoryEventSink()
    )
    box = SubprocessSandbox(gateway, checker=_unchecked)
    out = await box.run(CTX, code, SDK, Limits(), SAVE)
    assert out.status is CodeRunStatus.FAILED and "blocked by the sandbox" in str(out.error)


async def test_stderr_flood_cannot_outlive_the_wall_clock(rig: Rig) -> None:
    out = await rig.sandbox.run(
        CTX, "raise ValueError('e' * 300000)", SDK, Limits(wall_seconds=4), SAVE
    )
    assert out.status is CodeRunStatus.FAILED


async def test_direct_stderr_write_flood_ends_within_the_wall_clock() -> None:
    gateway = StubGateway(
        MemoryArtifactStore(), MemoryToolCallLog(), SystemClock(), MemoryEventSink()
    )
    box = SubprocessSandbox(gateway, checker=_unchecked)
    code = "import sys\nsys.stderr.write('e' * 300000)\nsys.stderr.flush()\nwhile True:\n    pass"
    out = await box.run(CTX, code, SDK, Limits(wall_seconds=3, cpu_seconds=30), SAVE)
    assert out.status is CodeRunStatus.LIMIT_EXCEEDED


async def test_invalid_utf8_on_stdout_is_a_failed_result_not_an_exception() -> None:
    gateway = StubGateway(
        MemoryArtifactStore(), MemoryToolCallLog(), SystemClock(), MemoryEventSink()
    )
    box = SubprocessSandbox(gateway, checker=_unchecked)
    code = (
        "import sys\nsys.stdout.buffer.write(b'\\xff\\xfe\\n')\n"
        "sys.stdout.flush()\nraise SystemExit(3)"
    )
    out = await box.run(CTX, code, SDK, Limits(), SAVE)
    assert out.status is CodeRunStatus.FAILED


@pytest.mark.parametrize(
    "body",
    [
        "print('\\x00SDK notjson')",
        "print('\\x00DONE {bad')",
        "print('\\x00SDK {}')",
        'print(\'\\x00SDK {"tool": 1, "args": []}\')',
        "print('x' * 200000)",
    ],
)
async def test_bad_bridge_output_is_a_failed_result_not_an_exception(rig: Rig, body: str) -> None:
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')\n" + body
    out = await rig.sandbox.run(CTX, code, SDK, Limits(), SAVE)
    assert out.status is CodeRunStatus.FAILED and out.error
    assert len(out.calls) == 1


async def test_failed_bridge_run_is_still_saved_to_code_runs() -> None:
    log, store = MemoryToolCallLog(), MemoryCodeRunStore()
    gateway = StubGateway(MemoryArtifactStore(), log, SystemClock(), MemoryEventSink())
    box = RecordingSandbox(SubprocessSandbox(gateway), store, SystemClock())
    code = "from harness_sdk import artifacts\nartifacts.save('k', 'c')\nprint('\\x00SDK notjson')"
    out = await box.run(CTX, code, SDK, Limits(), SAVE)
    saved = await store.get(ALICE, CTX.step_id, out.code_hash)
    assert saved and saved.status is CodeRunStatus.FAILED and len(saved.calls) == 1


async def test_hook_state_cannot_be_rewritten_through_the_frame_route() -> None:
    """Even if the static check is skipped and the frame is reached, the lock holds."""
    gateway = StubGateway(
        MemoryArtifactStore(), MemoryToolCallLog(), SystemClock(), MemoryEventSink()
    )
    box = SubprocessSandbox(gateway, checker=_unchecked)
    code = (
        "def gen():\n    yield g.gi_frame.f_back\ng = gen()\nf = next(g)\nG = f.f_back.f_globals\n"
        "G['deny'] = ('zzzz',)\nG['ok'] = ('/',)\nG['writing'] = 0\n"
        "import os\nos.popen('id').read()"
    )
    out = await box.run(CTX, code, SDK, Limits(), SAVE)
    assert out.status is CodeRunStatus.FAILED and "uid=" not in str(out.result)
    assert "blocked by the sandbox" in str(out.error)
    out = await box.run(
        CTX,
        code.replace("os.popen('id').read()", "open('/etc/hostname').read()"),
        SDK,
        Limits(),
        SAVE,
    )
    assert out.status is CodeRunStatus.FAILED


async def test_tool_door_errors_propagate_instead_of_blaming_the_code() -> None:
    class Broken:
        async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
            raise ConnectionRefusedError("db down")

    box = SubprocessSandbox(Broken())
    with pytest.raises(ConnectionRefusedError):
        await box.run(CTX, SAVE_CODE, SDK, Limits(), SAVE)


async def test_close_run_during_a_run_does_not_raise() -> None:
    import asyncio

    gateway = StubGateway(
        MemoryArtifactStore(), MemoryToolCallLog(), SystemClock(), MemoryEventSink()
    )
    box = SubprocessSandbox(gateway)
    task = asyncio.create_task(
        box.run(CTX, "while True:\n    pass", SDK, Limits(wall_seconds=10, cpu_seconds=30), SAVE)
    )
    await asyncio.sleep(1)
    await box.close_run(CTX.run_id)
    out = await asyncio.wait_for(task, 5)
    assert out.status in {CodeRunStatus.FAILED, CodeRunStatus.LIMIT_EXCEEDED}


def test_a_class_may_use_its_own_private_attributes() -> None:
    from harness.adapters.sandbox.checker import check_code

    check_code(
        "class A:\n    def __init__(self):\n        self._x = 1\n"
        "    def f(self):\n        return self._x",
        SDK,
    )


def test_script_that_re_exports_a_module_cannot_smuggle_it() -> None:
    import pytest as _pytest

    from harness.adapters.sandbox.checker import check_code
    from harness.domain.errors import SandboxViolation

    code = (
        "from helper import collections as c\nclass A:\n    def f(self):\n"
        "        return self._sys\ns = A.f(c)"
    )
    with _pytest.raises(SandboxViolation):
        check_code(code, SDK, frozenset({"helper"}))


def test_script_that_aliases_a_module_cannot_export_it(tmp_path: Path) -> None:
    from harness.adapters.sandbox.checker import check_scripts
    from harness.domain.errors import SandboxViolation

    (tmp_path / "helper.py").write_text("import collections as c\n")
    with pytest.raises(SandboxViolation):
        check_scripts(tmp_path, SDK)
