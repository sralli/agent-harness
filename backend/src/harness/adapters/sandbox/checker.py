"""Static check run before any code runs (architecture section 6).

Only `harness_sdk`, the skill's own scripts and an allow-listed standard library may be imported.
No threads, subprocesses, sockets or async. Pure functions; no I/O.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from pathlib import Path

from harness.domain.errors import SandboxViolation

ALLOWED_STDLIB = frozenset(
    {"json", "math", "re", "datetime", "hashlib", "collections", "typing", "dataclasses"}
    | {"itertools", "functools", "textwrap", "decimal", "statistics"}
)
# Builtins that reach files, the import system or the interpreter's namespaces. Banned as any
# name (a call, a value, an alias), not only as a direct call.
BANNED_NAMES = frozenset(
    {"eval", "exec", "compile", "open", "input", "breakpoint", "getattr", "setattr", "delattr"}
    | {"globals", "locals", "vars", "dir", "memoryview", "help", "exit", "quit"}
)
# Attributes that reach the interpreter or the OS through an allowed module (`dataclasses.sys`).
BANNED_ATTRS = frozenset(
    {"sys", "os", "modules", "builtins", "subprocess", "socket", "_socket", "tempfile", "shutil"}
    | {"importlib", "ctypes", "threading", "asyncio", "open", "system", "popen", "codecs", "io"}
    | {"inspect", "gc", "signal", "posix", "nt", "pathlib", "linecache", "traceback"}
)
BANNED_CALLS = BANNED_NAMES  # kept for callers that import the old name
# Frame, code and traceback internals: a generator or traceback hands back the caller's frame.
BANNED_FRAME_ATTRS = frozenset(
    {"gi_frame", "gi_code", "gi_yieldfrom", "cr_frame", "cr_code", "cr_await", "ag_frame"}
    | {"ag_code", "ag_await", "tb_frame", "tb_next", "f_back", "f_globals", "f_locals"}
    | {"f_builtins", "f_code", "f_trace", "func_globals", "co_code", "co_consts"}
)

Checker = Callable[[str, list[str], frozenset[str]], None]


def check_code(
    code: str, allowed_modules: list[str], extra_modules: frozenset[str] = frozenset()
) -> None:
    """Raise SandboxViolation unless `code` only uses allowed imports and calls.

    `allowed_modules` are the SDK modules; `extra_modules` are the skill's own script modules.
    A syntax error is a violation too: code that cannot be parsed cannot be vetted.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise SandboxViolation(f"syntax error: {exc.msg}") from exc
    allowed = [*allowed_modules, *extra_modules, *ALLOWED_STDLIB]
    imported = _imported_names(tree)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and node.attr.startswith("_")
            and isinstance(node.value, ast.Name)
            and node.value.id in imported
        ):
            raise SandboxViolation(f"private module attribute not allowed: {node.attr}")
        if isinstance(node, ast.AsyncFunctionDef | ast.Await | ast.AsyncFor | ast.AsyncWith):
            raise SandboxViolation("async code is not allowed")
        for name in _imported(node):
            if not any(name == m or name.startswith(m + ".") for m in allowed):
                raise SandboxViolation(f"import not allowed: {name}")
        _check_names(node)


def _check_names(node: ast.AST) -> None:
    """Reject dunders, banned builtins used in any way, and attributes that reach sys or os."""
    if isinstance(node, ast.Name) and (node.id in BANNED_NAMES or _dunder(node.id)):
        raise SandboxViolation(f"name not allowed: {node.id}")
    if isinstance(node, ast.Attribute) and (
        node.attr in BANNED_ATTRS or node.attr in BANNED_FRAME_ATTRS or _dunder(node.attr)
    ):
        raise SandboxViolation(f"attribute not allowed: {node.attr}")
    if isinstance(node, ast.alias) and (node.name.split(".")[-1] in BANNED_ATTRS | BANNED_NAMES):
        raise SandboxViolation(f"import not allowed: {node.name}")
    if isinstance(node, ast.alias) and _dunder(node.name):
        raise SandboxViolation(f"import not allowed: {node.name}")
    if isinstance(node, ast.arg) and _dunder(node.arg):
        raise SandboxViolation(f"name not allowed: {node.arg}")


def _imported_names(tree: ast.AST) -> set[str]:
    """Names bound by import statements: `import a.b` binds `a`, `import a as x` binds `x`."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names.update((a.asname or a.name.split(".")[0]) for a in node.names)
    return names


def _dunder(name: str) -> bool:
    return name.startswith("__") and name != "__name__"


def script_modules(scripts_dir: Path | None) -> frozenset[str]:
    """Top-level module names a skill's scripts folder provides."""
    if scripts_dir is None:
        return frozenset()
    return frozenset(
        p.stem if p.is_file() else p.name
        for p in scripts_dir.iterdir()
        if (p.suffix == ".py" and p.is_file()) or (p.is_dir() and not p.name.startswith("."))
    )


def check_scripts(scripts_dir: Path | None, allowed_modules: list[str]) -> None:
    """Skill scripts run in the sandbox too, so they pass the same check."""
    if scripts_dir is None:
        return
    own = script_modules(scripts_dir)
    for path in sorted(scripts_dir.rglob("*.py")):
        check_code(path.read_text(), allowed_modules, own)


def _imported(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    if isinstance(node, ast.ImportFrom):
        return [node.module or ""] if node.level == 0 else [""]  # relative import: unvetted
    return []
