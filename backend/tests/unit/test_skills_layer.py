"""Skills and agents import harness_sdk and the standard library only."""

import ast
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def test_skill_and_agent_code_imports_only_sdk_and_stdlib() -> None:
    scripts = [*(BACKEND / "skills").rglob("*.py"), *(BACKEND / "agents").rglob("*.py")]
    assert scripts, "expected at least the demo skill script"
    for script in scripts:
        for node in ast.walk(ast.parse(script.read_text())):
            roots: list[str] = []
            if isinstance(node, ast.Import):
                roots = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                roots = [(node.module or "").split(".")[0]]
            for root in roots:
                assert root == "harness_sdk" or root in sys.stdlib_module_names, (script, root)
