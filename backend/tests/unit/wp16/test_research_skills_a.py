"""WP16 acceptance tests: scope-research, find-competitors, resolve-companies, check-pages."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from tests.support import ALICE, make_ctx
from tests.unit.wp08.conftest import FIXTURES

from harness.adapters.memory import MemoryArtifactStore, SystemClock
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools import build_toolbox
from harness.domain.results import Limits
from harness.domain.types import CodeRunStatus

SKILLS = Path(__file__).resolve().parents[3] / "skills"
LIMITS = Limits(cpu_seconds=10, memory_mb=512, wall_seconds=20, max_sdk_calls=60)
TOOLS = (
    "docs.read",
    "products.search",
    "pages.fetch",
    "companies.resolve",
    "artifacts.save",
    "artifacts.get",
)


async def run_skill(
    name: str, fixtures: Path = FIXTURES, store: MemoryArtifactStore | None = None
) -> dict[str, Any]:  # Any: JSON result string
    store = store or MemoryArtifactStore()
    box = build_toolbox(fixtures, store, SystemClock())
    scripts = SKILLS / name / "scripts"
    out = await SubprocessSandbox(box).run(
        make_ctx(agent="research", allowed_tools=TOOLS),
        (scripts / "run.py").read_text(),
        ["harness_sdk"],
        LIMITS,
        TOOLS,
        scripts,
    )
    assert out.status is CodeRunStatus.OK, out.error
    assert out.result is not None
    result: dict[str, Any] = json.loads(out.result)  # Any: JSON
    result["_store"] = store
    return result


async def saved(result: dict[str, Any], kind: str) -> Any:  # Any: JSON content
    store: MemoryArtifactStore = result["_store"]
    rows = [r for r in await store.list_for_user(ALICE) if r.kind == kind]
    assert len(rows) == 1
    return json.loads(rows[0].content)


# --- acceptance: duplicate company becomes one row ------------------------------------------
async def test_duplicate_company_becomes_one_row() -> None:
    result = await run_skill("resolve-companies")
    listing = await saved(result, "company-list")
    names = [c["name"] for c in listing["companies"]]
    assert len(names) == len(set(names)) == 5
    orbiq = [c for c in listing["companies"] if c["name"].lower().startswith("orbiq")]
    assert len(orbiq) == 1 and sorted(orbiq[0]["result_ids"]) == ["S-2", "S-3"]
    nimble = [c for c in listing["companies"] if c["name"].startswith("NimbleRoom")]
    assert len(nimble) == 1 and sorted(nimble[0]["result_ids"]) == ["S-4", "S-5"]
    assert len(listing["manual_alternatives"]) == 3  # never merged by shared domain


async def test_same_name_on_different_domains_merges_by_name(tmp_path: Path) -> None:
    world = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, world)
    path = world / "search" / "results.json"
    data = json.loads(path.read_text())
    for hit in data["queries"]["camera-free occupancy sensor office"]:
        if hit["result_id"] == "S-3":
            hit["url"] = "https://orbiq-analytics.example/spot"
    path.write_text(json.dumps(data))
    listing = await saved(await run_skill("resolve-companies", world), "company-list")
    assert len(listing["companies"]) == 5


# --- acceptance: failing page is unverified, never a fact -----------------------------------
async def test_failing_page_is_unverified_never_a_fact() -> None:
    result = await run_skill("check-pages")
    assert result["unverified"] == [
        {"name": "Quillon Presence", "failed_urls": ["https://quillonpresence.example/product"]}
    ]
    checks = {c["name"]: c for c in await saved(result, "page-check")}
    quillon = checks["Quillon Presence"]
    assert quillon["status"] == "unverified"
    page = quillon["pages"][0]
    assert "503" in page["reason"] and "source_id" not in page and "content_hash" not in page
    nimble = checks["NimbleRoom Analytics"]
    assert nimble["status"] == "verified"
    assert [p["url"].rsplit("/", 1)[-1] for p in nimble["pages"]] == ["product", "pricing"]
    assert all(p["source_id"] and p["content_hash"] for p in nimble["pages"])
    orbiq = checks["Orbiq Spaces Inc"]
    assert len(orbiq["pages"]) == 1  # the same page under www and a tracking query is fetched once


async def test_one_failed_page_makes_the_whole_company_unverified(tmp_path: Path) -> None:
    world = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, world)
    (world / "competitors" / "nimbleroom_pricing.json").write_text(
        json.dumps(
            {
                "url": "https://nimbleroom.example/pricing",
                "fetch": {"status": 503, "error": "service unavailable", "body": None},
            }
        )
    )
    result = await run_skill("check-pages", world)
    pricing = "https://nimbleroom.example/pricing"
    assert {"name": "NimbleRoom Analytics", "failed_urls": [pricing]} in result["unverified"]
    nimble = {c["name"]: c for c in await saved(result, "page-check")}["NimbleRoom Analytics"]
    assert nimble["status"] == "unverified"
    by_url = {p["url"]: p for p in nimble["pages"]}
    assert by_url[pricing]["status"] == "unverified" and "source_id" not in by_url[pricing]
    assert by_url["https://nimbleroom.example/product"]["source_id"]  # the good page stays citable


# --- acceptance: snippets never become findings ---------------------------------------------
async def test_snippets_never_become_findings() -> None:
    leads_result = await run_skill("find-competitors")
    leads = await saved(leads_result, "competitor-leads")
    assert len(leads) == 10
    assert all(lead["evidence"] == "none" and "source_id" not in lead for lead in leads)
    assert not any(k in lead for lead in leads for k in ("finding", "claim", "fact"))
    pages = await saved(await run_skill("check-pages"), "page-check")
    resolved = await saved(await run_skill("resolve-companies"), "company-list")
    snippets = {lead["search_hint"] for lead in leads}
    for artifact in (pages, resolved):
        text = json.dumps(artifact)
        assert not any(s in text for s in snippets)


# --- scope-research asks only material questions --------------------------------------------
async def test_scope_is_known_from_the_overview_and_asks_nothing() -> None:
    scope = await saved(await run_skill("scope-research"), "research-scope")
    assert scope["questions"] == []
    assert scope["segment"] == {"state": "known", "value": "office buildings"}
    assert scope["geography"] == {"state": "known", "value": "US, UK"}
    assert scope["boundary"]["state"] == "known"


async def test_scope_asks_only_about_what_is_missing(tmp_path: Path) -> None:
    world = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, world)
    overview = world / "venture" / "overview.md"
    overview.write_text(overview.read_text().replace("office buildings in the US and the UK", ""))
    scope = await saved(await run_skill("scope-research", world), "research-scope")
    assert scope["segment"] == {"state": "unknown"}
    assert scope["geography"] == {"state": "unknown"}
    assert scope["boundary"]["state"] == "known"
    assert len(scope["questions"]) == 2


@pytest.mark.parametrize(
    "name", ["scope-research", "find-competitors", "resolve-companies", "check-pages"]
)
def test_skill_front_matter_loads(name: str) -> None:
    text = (SKILLS / name / "SKILL.md").read_text()
    assert f"name: {name}" in text and 'version: "1"' in text
