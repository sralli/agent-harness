"""WP20 acceptance tests: shared skills."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SKILLS = Path(__file__).resolve().parents[2] / "skills"


def load(skill: str, module: str) -> ModuleType:
    path = SKILLS / skill / "scripts" / "run.py"
    spec = importlib.util.spec_from_file_location(module, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module] = mod
    spec.loader.exec_module(mod)
    return mod


OPINIONS = [
    ("The camera-free sensor is patentable in the US.", "patentability"),
    ("We have freedom to operate in the UK.", "freedom_to_operate"),
    ("Our product does not infringe the cited family.", "freedom_to_operate"),
    ("Proposed claim language: 1. A sensor comprising a radar.", "claim_drafting"),
    ("The filing deadline is 12 months from today.", "deadline_wording"),
]


@pytest.mark.parametrize(("draft", "category"), OPINIONS)
def test_legal_boundary_check_blocks_opinion_phrase(draft: str, category: str) -> None:
    mod = load("legal-boundary-check", "boundary_check")
    res = mod.check(f"Summary of options.\n{draft}\nEnd.")
    assert res["status"] == "blocked"
    assert category in {f["category"] for f in res["flags"]}


def test_legal_boundary_check_passes_a_neutral_draft() -> None:
    mod = load("legal-boundary-check", "boundary_check")
    res = mod.check("Candidate B has the strongest business case; counsel decides filing.")
    assert res == {"status": "ok", "flags": []}


def test_explain_change_names_every_changed_field_and_its_input() -> None:
    mod = load("explain-change", "explain_change")
    old = {"price": 10, "region": "US", "name": "A"}
    new = {"price": 12, "region": "UK", "name": "A", "units": "usd"}
    rows = mod.explain(old, new, {"price": "pricing@2", "region": "scope@3"})
    by_field = {r["field"]: r for r in rows}
    assert set(by_field) == {"price", "region", "units"}
    assert by_field["price"] == {"field": "price", "old": 10, "new": 12, "changed_by": "pricing@2"}
    assert by_field["region"]["changed_by"] == "scope@3"
    assert by_field["units"]["old"] == "Unknown"
    assert by_field["units"]["changed_by"] == "Unknown"


def test_partial_result_report_says_what_is_missing_and_why() -> None:
    mod = load("partial-result-report", "partial_report")
    rep = mod.report(["a", "b", "c"], ["a"], {"b": "page fetch failed"})
    assert rep["status"] == "partial"
    assert rep["missing"] == [
        {"item": "b", "reason": "page fetch failed"},
        {"item": "c", "reason": "Unknown"},
    ]
    assert mod.report(["a"], [], {})["status"] == "blocked"
    assert mod.report(["a"], ["a"], {})["status"] == "complete"


def test_cite_excerpt_saves_only_exact_quotes(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = load("cite-excerpt", "cite_excerpt")
    saved: list[tuple[str, str]] = []

    def fake_excerpt(source_id: str, quote: str) -> dict[str, str]:
        saved.append((source_id, quote))
        return {"excerpt_id": "ex1"}

    monkeypatch.setattr(mod.evidence, "excerpt", fake_excerpt)
    text = "The sensor  detects\npresence at 60 GHz."
    assert mod.cite("s1", text, "detects\npresence") == {"status": "ok", "excerpt_id": "ex1"}
    assert mod.cite("s1", text, "detects presence")["status"] == "unverified"  # not byte for byte
    assert mod.cite("s1", text, "detects absence")["status"] == "unverified"
    assert mod.cite("s1", text, "")["status"] == "unverified"
    assert saved == [("s1", "detects\npresence")]


def test_cite_excerpt_returns_unverified_when_the_door_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod = load("cite-excerpt", "cite_excerpt")

    def refuse(source_id: str, quote: str) -> dict[str, str]:
        raise mod.ToolError("failed: quote not in source")

    monkeypatch.setattr(mod.evidence, "excerpt", refuse)
    res = mod.cite("s1", "abc def", "abc")
    assert res["status"] == "unverified" and "not saved" in res["reason"]


def test_write_subagent_brief_is_read_only_and_deterministic() -> None:
    mod = load("write-subagent-brief", "subagent_brief")
    a = mod.write_brief("Check page", ["s2", "s1"], ["pages.fetch"], ["claim"])
    b = mod.write_brief("Check page", ["s1", "s2"], ["pages.fetch"], ["claim"])
    assert a["status"] == "ok" and a["subtask_id"] == b["subtask_id"]
    assert mod.write_brief("x", [], ["pages.fetch", "artifacts.save"], [])["status"] == "refused"
    assert mod.write_brief("x", [], ["some.future_tool"], [])["status"] == "refused"


def test_merge_and_verify_keeps_conflicts_and_flags_missing_evidence() -> None:
    mod = load("merge-and-verify", "merge_verify")
    out = mod.merge(
        [
            {"key": "price", "value": "10", "excerpt_id": "e1", "source": "x"},
            {"key": "price", "value": "12", "excerpt_id": "e2", "source": "x"},
            {"key": "range", "value": "8m", "excerpt_id": "", "source": "x"},
        ]
    )
    assert out["conflicts"] == ["price"]
    assert out["unverified"] == ["range"]
    price = out["items"][0]
    assert price["values"] == ["10", "12"] and price["status"] == "verified"
