"""The program every sandboxed run starts with (`python -I -c <prelude>`).

It sets the CPU (and, locally, address-space) limit, preloads the allowed modules, then installs
an audit hook and runs the code. The audit hook is the runtime lock and it sees the interpreter's
own events, so it holds even when code reaches a module through a route the static check missed:
no sockets, no processes, no `os.exec*`/`fork`, no file writes or deletes, and reads only under the
interpreter, the SDK and the skill's scripts, and no new threads.

The hook is a best-effort lock: it stops accidental misuse and the routes the static check lets
through, but code that reaches interpreter internals could still undo it, because an in-process
lock cannot be made watertight. Docker is the security boundary; in Docker the container's own
limits (no network, read-only root, memory, pids) come on top of this hook.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from harness.adapters.sandbox.checker import ALLOWED_STDLIB
from harness.domain.results import Limits

_PRELUDE = """
def _main():
    import json, os, resource, sys, tempfile
    P = json.loads({payload!r})
    resource.setrlimit(resource.RLIMIT_CPU, (P["cpu"], P["cpu"]))
    if P["as_limit"]:
        resource.setrlimit(resource.RLIMIT_AS, (P["as_limit"], P["as_limit"]))
    sys.path[:0] = P["paths"]
    root = tempfile.mkdtemp(dir=os.getcwd())  # inside the run's own temp dir, removed with it
    for rel, text in P["scripts"].items():
        dest = os.path.join(root, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w") as fh:
            fh.write(text)
    if P["scripts"]:
        sys.path.insert(0, root)
    for name in P["preload"]:
        __import__(name)
    import linecache, traceback  # so a traceback can be printed after the hook is on
    if P["guard"]:
        # All hook state is immutable and lives in this function's closure, not in module globals.
        ok = tuple(os.path.realpath(p) + os.sep for p in
                   [*sys.path, sys.prefix, sys.base_prefix, sys.exec_prefix, root] if p)
        deny = ("socket.", "subprocess.", "os.system", "os.exec", "os.fork", "os.posix_spawn",
                "os.spawn", "os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.chmod",
                "os.chown", "os.truncate", "os.symlink", "os.link", "os.utime", "os.kill",
                "os.putenv", "shutil.", "ctypes.", "pty.", "fcntl.", "mmap.", "os.startfile",
                "resource.setrlimit", "_thread.start_new_thread")
        writing = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
        realpath, fsdecode, sep = os.path.realpath, os.fsdecode, os.sep
        def readable(path):
            if isinstance(path, int):
                return True
            return (realpath(fsdecode(path)) + sep).startswith(ok)
        def hook(event, args):
            if event.startswith(deny):
                raise OSError("blocked by the sandbox: " + event)
            if event == "open":
                flags = args[2] if isinstance(args[2], int) else 0
                if flags & writing or not readable(args[0]):
                    raise OSError("blocked by the sandbox: open")
            elif event in ("os.listdir", "os.scandir") and args[0] is not None:
                if not readable(args[0]):
                    raise OSError("blocked by the sandbox: " + event)
        sys.addaudithook(hook)
    return compile(P["code"], "<sandbox>", "exec")
_code = _main()
del _main
exec(_code, {{"__name__": "__main__"}})
"""


def build_prelude(
    code: str,
    limits: Limits,
    sdk_dir: str,
    scripts_dir: Path | None,
    *,
    cap_address_space: bool,
    runtime_guard: bool = True,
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
            "preload": sorted(ALLOWED_STDLIB | {"harness_sdk", "harness_sdk.client"}),
            "guard": runtime_guard,
        }
    )
    return _PRELUDE.format(payload=payload)
