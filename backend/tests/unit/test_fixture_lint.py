"""The fixture lint catches broken fixtures (WP07)."""

import importlib.util
import json
import shutil
from pathlib import Path
from types import ModuleType

import pytest

FIX = Path(__file__).parents[2] / "fixtures"


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("lint_fixtures", FIX / "lint_fixtures.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    dest = tmp_path / "fx"
    shutil.copytree(FIX, dest)
    return dest


def _errors(root: Path) -> list[str]:
    return list(_module().lint(root))


def _edit(path: Path, fn) -> None:  # noqa: ANN001  # test helper
    data = json.loads(path.read_text())
    fn(data)
    path.write_text(json.dumps(data))


def test_clean_fixtures_pass() -> None:
    assert _errors(FIX) == []


def test_missing_label(copy: Path) -> None:
    f = copy / "competitors/harrowgate_product.html"
    f.write_text(f.read_text().split("\n", 1)[1])
    assert any("harrowgate_product.html" in e and "label" in e for e in _errors(copy))


def test_duplicate_publication_id(copy: Path) -> None:
    _edit(
        copy / "patents/publications.json",
        lambda d: d["publications"][1].update(publication_id="SYN-US-1100001"),
    )
    assert any("duplicate id SYN-US-1100001" in e for e in _errors(copy))


def test_duplicate_family_across_changes(copy: Path) -> None:
    _edit(copy / "changes/new_family_E.json", lambda d: d["family"].update(family_id="SYN-FAM-A"))
    assert any("duplicate id SYN-FAM-A" in e for e in _errors(copy))


def test_non_syn_id(copy: Path) -> None:
    _edit(
        copy / "patents/publications.json",
        lambda d: d["publications"][0].update(publication_id="US11000012B2"),
    )
    assert any("not a SYN- id" in e for e in _errors(copy))


def test_trap_without_test(copy: Path) -> None:
    f = copy / "TRAPS.md"
    f.write_text(f.read_text() + "| T99 new trap | `golden/research_expected.json` | |\n")
    assert any("trap without a test" in e for e in _errors(copy))
