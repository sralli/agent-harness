"""Skills and agents import harness_sdk and the standard library only."""

import ast
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def test_skill_scripts_import_only_sdk_and_stdlib() -> None:
    for script in (BACKEND / "skills").rglob("*.py"):
        for node in ast.walk(ast.parse(script.read_text())):
            roots: list[str] = []
            if isinstance(node, ast.Import):
                roots = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                roots = [(node.module or "").split(".")[0]]
            for root in roots:
                assert root == "harness_sdk" or root in sys.stdlib_module_names, (script, root)
