"""WP25 acceptance tests: the README covers the brief's 'What to submit' list (R34, R50)."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
README = (ROOT / "README.md").read_text()
HEADINGS = {m.group(1).strip().lower() for m in re.finditer(r"^#{2,3} (.+)$", README, re.M)}
Json = dict[str, object]


def asks() -> list[Json]:
    loaded: Json = yaml.safe_load((ROOT / "docs" / "asks.yaml").read_text())
    rows = loaded["asks"]
    assert isinstance(rows, list)
    return rows


def test_readme_states_setup_dependencies_checks_and_approvals() -> None:
    """R34: setup and test commands, dependencies, what the checks run, how approvals work."""
    for command in ("make setup", "make check", "make demo", "make record", "make test-fast"):
        assert command in README, command
    for dependency in ("Python 3.12", "uv", "Node", "Postgres", "Docker"):
        assert dependency in README, dependency
    for check in ("ruff", "pyright", "import-linter", "pytest", "secret scan"):
        assert check in README, check
    approvals = README.split("## Approvals", 1)[1].split("\n## ", 1)[0].lower()
    for word in ("fingerprint", "reject", "send once", "stale", "approve"):
        assert word in approvals, word


def test_readme_covers_every_item_in_what_to_submit() -> None:
    """R50: repo, README, fixtures, demo, limitations, plus the rest of 'What to submit'."""
    wanted = {
        "setup and test commands": "setup",
        "architecture": "architecture",
        "how to add an agent": "how to add an agent",
        "fixtures, templates, expected outputs, conversations": "fixtures",
        "state diagrams or tables": "workflow state tables",
        "tool schemas": "tool schemas",
        "decision rules": "decision rules",
        "structured json and readable summaries, traced to evidence": "evidence",
        "demo": "demo",
        "limitations and next steps": "limitations",
    }
    for item, heading in wanted.items():
        assert any(heading in h for h in HEADINGS), f"README has no section for: {item}"
    for link in (
        "docs/tool-schemas.md",
        "docs/decision-rules.md",
        "docs/decisions.md",
        "docs/architecture.md",
        "backend/fixtures",
        "docs/recording.md",
        "scripts/new_agent.py",
    ):
        assert link in README, link
        assert (ROOT / link.split("#")[0]).exists(), link
    for folder in ("templates", "golden", "conversations"):
        assert (ROOT / "backend" / "fixtures" / folder).is_dir(), folder
    limits = README.split("## Limitations", 1)[1]
    assert "D31" in limits and "#34" in limits
    assert re.search(r"not (a )?(security )?boundary|not airtight|can be bypassed", limits, re.I)
    assert "## Next steps" in README


def test_every_ask_r1_to_r59_is_in_the_table_with_its_tests() -> None:
    table = README.split("## Every brief ask and its test", 1)[1].split("\n## ", 1)[0]
    rows = asks()
    assert [r["id"] for r in rows] == [f"R{i}" for i in range(1, 60)]
    for row in rows:
        line = next((ln for ln in table.splitlines() if ln.startswith(f"| {row['id']} |")), None)
        assert line is not None, f"{row['id']} missing from the README table"
        n = int(str(row["id"])[1:])
        ask_file = next((ROOT / "backend" / "tests" / "asks").glob(f"test_r{n:02d}_*.py"))
        assert ask_file.name in line, f"{row['id']} row does not name {ask_file.name}"
        tests = row["tests"]
        assert isinstance(tests, list)
        for t in tests:
            path = str(t["test"]).split("::")[0]
            assert (ROOT / path.split("/", 1)[0]).exists() and (ROOT / path).exists(), path
            assert Path(path).name in line, f"{row['id']} row does not name {path}"
