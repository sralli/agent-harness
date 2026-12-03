"""R13: All fictional inputs included  (packages: WP07)"""

import importlib.util
import json
from pathlib import Path

FIX = Path(__file__).parents[2] / "fixtures"


def _lint() -> list[str]:
    spec = importlib.util.spec_from_file_location("lint_fixtures", FIX / "lint_fixtures.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.lint()  # type: ignore[no-any-return]  # dynamically loaded script


def test_r13() -> None:
    assert _lint() == []
    for folder in (
        "notes",
        "people",
        "history",
        "venture",
        "templates",
        "competitors",
        "reviews",
        "keywords",
        "patents",
        "changes",
        "golden",
        "conversations",
    ):
        assert any((FIX / folder).iterdir()), folder
    assert len(list((FIX / "templates").glob("*.json"))) == 2
    assert len(list((FIX / "notes").glob("INV-*.md"))) == 4
    people = json.loads((FIX / "people/contributors.json").read_text())["contributors"]
    assert {p["kind"] for p in people} == {"internal"}
