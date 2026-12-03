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
    return list(mod.lint())


def _load(rel: str) -> dict:  # type: ignore[type-arg]  # fixture JSON shape varies by file
    return json.loads((FIX / rel).read_text())


def test_r13() -> None:
    assert _lint() == []  # labels, unique SYN- ids, traps listed
    assert len(list((FIX / "notes").glob("INV-*.md"))) == 4  # engineering notes
    people = _load("people/contributors.json")["contributors"]
    assert people and {p["kind"] for p in people} == {"internal"}
    disclosures = _load("history/disclosures.json")["disclosures"]
    assert disclosures and all(d["date"] and d["invention_id"] for d in disclosures)
    assert len(_load("venture/priorities.json")["priorities"]) == 4  # business priorities
    for name in ("disclosure_form", "filing_worksheet"):  # blank templates
        tpl = _load(f"templates/{name}.json")
        assert tpl["values"] == {} and any(f["required"] for f in tpl["fields"])
    pubs = _load("patents/publications.json")["publications"]
    assert all(p["publication_id"].startswith("SYN-") for p in pubs)
    assert all(".example/" in p["source_url"] for p in pubs)
    for rel in (
        "search/results.json",
        "competitors",
        "alternatives",
        "reviews/reviews.json",
        "keywords/keywords.json",
    ):
        assert (FIX / rel).exists(), rel
    assert len(_load("reviews/reviews.json")["reviews"]) == 20
    assert len(_load("keywords/keywords.json")["keywords"]) == 10
