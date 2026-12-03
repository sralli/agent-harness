"""The part of each allow-listed standard library module that sandboxed code may use.

A deny-list of dangerous attributes always misses one (`typing.operator`, `dataclasses.sys`,
`typing.get_type_hints` which evaluates strings). So the rule is the other way round: code may use
only the public, non-module attributes of the allow-listed modules, minus a few helpers that
evaluate strings. A module name may only appear as the base of an attribute (`json.loads`), never
as a bare value, so it cannot be aliased (`m = json`) past the check.
"""

from __future__ import annotations

import ast
import importlib
import sys
from collections.abc import Mapping
from types import MappingProxyType, ModuleType

from harness.domain.errors import SandboxViolation

ALLOWED_STDLIB = frozenset(
    {"json", "math", "re", "datetime", "hashlib", "collections", "typing", "dataclasses"}
    | {"itertools", "functools", "textwrap", "decimal", "statistics"}
)
# Public helpers that evaluate or build code from strings.
EVALUATING = frozenset({"get_type_hints", "ForwardRef", "make_dataclass", "evaluate", "template"})


def _surface(name: str) -> frozenset[str]:
    module = importlib.import_module(name)
    return frozenset(
        attr
        for attr in dir(module)
        if not attr.startswith("_")
        and not isinstance(getattr(module, attr), ModuleType)
        and attr not in EVALUATING
    )


SURFACE: Mapping[str, frozenset[str]] = MappingProxyType(
    {name: _surface(name) for name in ALLOWED_STDLIB}
)
_ALL_SURFACE: frozenset[str] = frozenset[str]().union(*SURFACE.values())
_MODULE_NAMES = frozenset(sys.stdlib_module_names)


def _check_from_import(node: ast.ImportFrom, bound: dict[str, str]) -> None:
    for alias in node.names:
        if node.module is not None and node.module in SURFACE:
            if alias.name not in SURFACE[node.module]:
                raise SandboxViolation(f"not allowed from {node.module}: {alias.name}")
        elif alias.name in ALLOWED_STDLIB:  # a module re-exported by the SDK or a script
            bound[alias.asname or alias.name] = alias.name
        elif alias.name in _MODULE_NAMES:
            raise SandboxViolation(f"module re-export not allowed: {alias.name}")


def check_annotations(tree: ast.AST) -> None:
    """Reject string annotations: typing and pydantic evaluate them (`singledispatch.register`,
    `BaseModel` fields), so a string there is code that runs outside this check."""
    for node in ast.walk(tree):
        notes: list[ast.expr | None] = []
        if isinstance(node, ast.arg):
            notes = [node.annotation]
        elif isinstance(node, ast.FunctionDef):
            notes = [node.returns]
        elif isinstance(node, ast.AnnAssign):
            notes = [node.annotation]
        for note in notes:
            if note is not None and any(
                isinstance(n, ast.Constant) and isinstance(n.value, str) for n in ast.walk(note)
            ):
                raise SandboxViolation("string annotations are not allowed")


def check_surface(tree: ast.AST) -> None:
    """Raise SandboxViolation for any use of a standard library module beyond its surface."""
    check_annotations(tree)
    bound: dict[str, str] = {}  # name in the code -> allow-listed module
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in ALLOWED_STDLIB:
                    bound[alias.asname or alias.name] = alias.name
                elif alias.name.split(".")[0] in ALLOWED_STDLIB:
                    raise SandboxViolation(f"submodule import not allowed: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            _check_from_import(node, bound)
    based = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in bound and id(node) not in based:
            raise SandboxViolation(f"module used as a value: {node.id}")
        if isinstance(node, ast.Attribute):
            base = node.value
            if isinstance(base, ast.Name) and base.id in bound:
                if node.attr not in SURFACE[bound[base.id]]:
                    raise SandboxViolation(f"not allowed: {bound[base.id]}.{node.attr}")
            elif node.attr in _MODULE_NAMES and node.attr not in _ALL_SURFACE:
                raise SandboxViolation(f"module attribute not allowed: {node.attr}")
            elif node.attr in EVALUATING:
                raise SandboxViolation(f"attribute not allowed: {node.attr}")
