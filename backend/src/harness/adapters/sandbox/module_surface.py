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
# `update_wrapper` and `wraps` copy another function's globals or annotations over a function's own,
# and `singledispatch` evaluates string annotations: all of them are ways to run a string.
# `BaseModel` and friends (pydantic) evaluate string annotations too.
EVALUATING = frozenset(
    {"get_type_hints", "ForwardRef", "make_dataclass", "evaluate", "template", "update_wrapper"}
    | {"wraps", "WRAPPER_ASSIGNMENTS", "WRAPPER_UPDATES", "singledispatch", "singledispatchmethod"}
    | {"BaseModel", "TypeAdapter", "create_model", "validate_call", "model_rebuild"}
)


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
        if alias.name in EVALUATING:
            raise SandboxViolation(f"not allowed: {alias.name}")
        if node.module is not None and node.module in SURFACE:
            if alias.name not in SURFACE[node.module]:
                raise SandboxViolation(f"not allowed from {node.module}: {alias.name}")
        elif alias.name in ALLOWED_STDLIB:  # a module re-exported by the SDK or a script
            bound[alias.asname or alias.name] = alias.name
        elif alias.name in _MODULE_NAMES:
            raise SandboxViolation(f"module re-export not allowed: {alias.name}")


def _has_string(expr: ast.AST) -> bool:
    return any(isinstance(n, ast.Constant) and isinstance(n.value, str) for n in ast.walk(expr))


def _is_typing(expr: ast.expr, bound: dict[str, str], typing_names: set[str]) -> bool:
    """True for `typing.X` and for a name imported from typing (`Optional`)."""
    if isinstance(expr, ast.Name):
        return expr.id in typing_names
    return (
        isinstance(expr, ast.Attribute)
        and isinstance(expr.value, ast.Name)
        and bound.get(expr.value.id) == "typing"
    )


def check_annotations(tree: ast.AST) -> None:
    """Reject string annotations: typing and pydantic evaluate them (`singledispatch.register`,
    `BaseModel` fields), so a string there is code that runs outside this check."""
    for node in ast.walk(tree):
        notes: list[ast.expr | None] = []
        if isinstance(node, ast.arg):
            notes = [node.annotation]
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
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
                    if alias.asname is not None:
                        raise SandboxViolation(f"import alias not allowed: {alias.name}")
                    bound[alias.name] = alias.name
                elif alias.name.split(".")[0] in ALLOWED_STDLIB:
                    raise SandboxViolation(f"submodule import not allowed: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            _check_from_import(node, bound)
    typing_names = {
        a.asname or a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module == "typing"
        for a in n.names
    }
    based = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in EVALUATING:
            raise SandboxViolation(f"name not allowed: {node.id}")
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and (node.value.startswith("__") or node.value in EVALUATING)
        ):
            raise SandboxViolation("dunder or evaluator name in a string is not allowed")
        if (
            isinstance(node, ast.Subscript)
            and _is_typing(node.value, bound, typing_names)
            and _has_string(node.slice)
        ):
            raise SandboxViolation("a string inside a typing subscript is a forward reference")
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
