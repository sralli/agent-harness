"""WP06 acceptance tests: regeneration is stable, the SDK type-checks, views restrict imports."""

import importlib
import json
import subprocess
import sys
from pathlib import Path

from harness.domain.tools import CATALOG

BACKEND = Path(__file__).resolve().parents[2]
SCRIPT = BACKEND.parent / "scripts" / "gen_sdk.py"
GROUPS = {t.split(".")[0] for t in CATALOG}


def _py(*args: str, code: str | None = None) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, *(["-c", code] if code else [str(SCRIPT), *args])]
    return subprocess.run(
        cmd, capture_output=True, text=True, cwd=BACKEND, env={"PYTHONPATH": "src:."}
    )


def test_regenerating_from_unchanged_catalog_produces_no_diff() -> None:
    done = _py("--check")
    assert done.returncode == 0, done.stdout + done.stderr


def test_one_module_per_group_with_every_tool() -> None:
    for tool in CATALOG:
        group, fn = tool.split(".")
        mod = importlib.import_module(f"harness_sdk.{group}")
        assert callable(getattr(mod, fn)), tool
    assert {p.stem for p in (BACKEND / "harness_sdk").glob("*.py")} & GROUPS == GROUPS


def test_pyright_strict_passes_on_generated_sdk() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "pyright", "harness_sdk"],
        capture_output=True,
        text=True,
        cwd=BACKEND,
    )
    assert done.returncode == 0, done.stdout


def test_request_send_returns_approval_required_not_a_delivery() -> None:
    code = (
        "import io, sys, json\n"
        "from harness_sdk import packets\n"
        "sys.stdin = io.StringIO(json.dumps({'outcome': 'approval_required', 'error': 'wait', "
        "'data': {}}) + '\\n')\n"
        "sys.stdout = io.StringIO()\n"
        "r = packets.request_send('p1', 1)\n"
        "sys.stdout = sys.__stdout__\n"
        "print(type(r).__name__)"
    )
    done = _py(code=code)
    assert done.stdout.strip() == "ApprovalRequired", done.stderr


def test_importing_a_module_the_agent_lacks_fails_with_clear_error() -> None:
    code = (
        "from harness_sdk import catalog, view\n"
        "view.restrict(catalog.AGENT_MODULES['research'])\n"
        "from harness_sdk import pages\n"
        "try:\n    from harness_sdk import patents\n"
        "except view.ModuleNotAllowed as e:\n    print(e)\n"
    )
    done = _py(code=code)
    assert "harness_sdk.patents is not available to this agent" in done.stdout, done.stderr


def test_agent_views_match_the_catalog() -> None:
    from harness_sdk.catalog import AGENT_MODULES

    for agent, mods in AGENT_MODULES.items():
        want = {t.split(".")[0] for t, s in CATALOG.items() if agent in s.agents}
        assert set(mods) == want


def test_tool_schema_doc_lists_every_tool() -> None:
    text = (BACKEND.parent / "docs" / "tool-schemas.md").read_text()
    for tool, spec in CATALOG.items():
        assert f"## `{tool}`" in text
        assert json.dumps(spec.input_model.model_json_schema(), indent=2, sort_keys=True) in text


def test_request_send_never_returns_a_delivery() -> None:
    code = (
        "import io, sys, json\n"
        "from harness_sdk import packets\n"
        "from harness_sdk.client import ToolError\n"
        "sys.stdin = io.StringIO(json.dumps({'outcome': 'ok', 'error': None, "
        "'data': {'delivery_id': 'd1'}}) + '\\n')\n"
        "sys.stdout = io.StringIO()\n"
        "try:\n    r = packets.request_send('p1', 1)\n"
        "except ToolError:\n    r = 'raised'\n"
        "sys.stdout = sys.__stdout__\n"
        "print(r)"
    )
    assert _py(code=code).stdout.strip() == "raised"


def test_module_imported_before_restrict_is_blocked_too() -> None:
    code = (
        "import harness_sdk.patents\n"
        "from harness_sdk import catalog, view\n"
        "view.restrict(catalog.AGENT_MODULES['research'])\n"
        "try:\n    from harness_sdk import patents\n    print('imported')\n"
        "except view.ModuleNotAllowed as e:\n    print(e)\n"
    )
    assert "harness_sdk.patents is not available" in _py(code=code).stdout


def test_every_allowed_module_imports_and_others_do_not_under_each_agent_view() -> None:
    from harness_sdk.catalog import AGENT_MODULES, ALL_MODULES

    for agent, allowed in AGENT_MODULES.items():
        code = (
            "from harness_sdk import catalog, view\n"
            f"view.restrict(catalog.AGENT_MODULES[{agent!r}])\n"
            "import importlib\n"
            f"for m in {list(allowed)!r}:\n    importlib.import_module('harness_sdk.' + m)\n"
            f"for m in {[m for m in ALL_MODULES if m not in allowed]!r}:\n"
            "    try:\n        importlib.import_module('harness_sdk.' + m)\n"
            "    except view.ModuleNotAllowed:\n        continue\n"
            "    raise SystemExit('importable: ' + m)\n"
            "print('ok')"
        )
        done = _py(code=code)
        assert done.stdout.strip() == "ok", (agent, done.stdout, done.stderr)
