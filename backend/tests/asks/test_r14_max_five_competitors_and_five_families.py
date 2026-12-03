"""R14: Max five competitors and five families  (packages: WP07)"""

import json
import re
from pathlib import Path

FIX = Path(__file__).parents[2] / "fixtures"


def test_r14() -> None:
    golden = json.loads((FIX / "golden/research_expected.json").read_text())
    assert len(golden["competitors"]) == 5
    base = json.loads((FIX / "patents/publications.json").read_text())
    extra = json.loads((FIX / "changes/new_family_E.json").read_text())
    families = {f["family_id"] for f in base["families"]} | {extra["family"]["family_id"]}
    assert len(families) == 5
    search = json.loads((FIX / "search/results.json").read_text())
    domains = {
        re.sub(r"^www\.", "", re.sub(r"https://([^/]+)/.*", r"\1", r["url"]))
        for r in search["queries"]["camera-free occupancy sensor office"]
    }
    assert len(domains) == 5
