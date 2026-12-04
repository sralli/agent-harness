"""Checks on what a model-written run did, whatever its output contract says."""

from __future__ import annotations

import ast

from harness.core.loop.step_checks import CheckFailure
from harness.domain.results import CodeRunResult
from harness.domain.types import ToolOutcome

SEARCH_TOOLS = ("products.search", "patents.search", "docs.list")
BROAD = frozenset({"Exception", "BaseException"})


def search_failures(out: CodeRunResult) -> list[CheckFailure]:
    """Every search or list call of the run came back empty: the queries were the problem."""
    searches = [
        c for c in out.calls if c.tool in SEARCH_TOOLS and c.result.outcome is ToolOutcome.OK
    ]
    if not searches or any(c.result.data.get("items") for c in searches):
        return []
    queries = ", ".join(f"'{c.args.get('query', '')}'" for c in searches)
    return [
        CheckFailure(
            "run.empty_searches",
            f"all {len(searches)} searches returned no results; queries were {queries}; "
            "search matches every word, so use fewer and more general words",
        )
    ]


def swallowed_errors(code: str, sdk_names: frozenset[str] | None = None) -> list[CheckFailure]:
    """`try: <tool call> except Exception: continue` hides a failed call from the contract."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    names = sdk_names if sdk_names is not None else _sdk_names(tree)
    out: list[CheckFailure] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try) or not _calls_tool(node, names):
            continue
        for handler in node.handlers:
            if _broad(handler) and all(
                isinstance(s, ast.Continue | ast.Pass) for s in handler.body
            ):
                out.append(
                    CheckFailure(
                        "run.swallowed_error",
                        f"line {handler.lineno}: do not swallow tool errors; report them or mark "
                        "the item unverified with the reason",
                    )
                )
    return out


def _sdk_names(tree: ast.AST) -> frozenset[str]:
    return frozenset(
        a.asname or a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module == "harness_sdk"
        for a in n.names
    )


def _calls_tool(node: ast.Try, names: frozenset[str]) -> bool:
    return any(
        isinstance(c, ast.Call)
        and isinstance(c.func, ast.Attribute)
        and isinstance(c.func.value, ast.Name)
        and c.func.value.id in names
        for stmt in node.body
        for c in ast.walk(stmt)
    )


def _broad(handler: ast.ExceptHandler) -> bool:
    kind = handler.type
    return kind is None or (isinstance(kind, ast.Name) and kind.id in BROAD)
