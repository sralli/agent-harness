"""WP17 acceptance tests: voice-of-customer, type-findings, competitor matrix, experiment, agent."""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path
from typing import Any

from harness_sdk.gates import ArtifactView, GateInput, GateStatus, StepView
from tests.support import ALICE, make_ctx
from tests.unit.wp08.conftest import FIXTURES

from harness.adapters.memory import MemoryArtifactStore, SystemClock
from harness.adapters.plugins.agents import YamlAgentRegistry
from harness.adapters.plugins.skills import PluginSkills
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools import build_toolbox
from harness.domain.results import Limits
from harness.domain.types import CodeRunStatus

BACKEND = Path(__file__).resolve().parents[3]
SKILLS = BACKEND / "skills"
AGENTS = BACKEND / "agents"
TOOLS = (
    "docs.read",
    "products.search",
    "pages.fetch",
    "companies.resolve",
    "reviews.query",
    "keywords.query",
    "evidence.excerpt",
    "artifacts.save",
    "artifacts.get",
)
LIMITS = Limits(cpu_seconds=20, memory_mb=512, wall_seconds=30, max_sdk_calls=60)
PIPELINE = (
    "voice-of-customer",
    "type-findings",
    "build-competitor-matrix",
    "propose-experiment",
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


def golden() -> dict[str, Any]:  # Any: JSON
    return json.loads((FIXTURES / "golden" / "research_expected.json").read_text())


def cell_text(cell: dict[str, Any]) -> str:  # Any: JSON cell
    return str(cell.get("value", ""))


# --- acceptance: the conflicting price shows both values with sources -------------------------
async def test_conflicting_price_shows_both_values_with_sources() -> None:
    matrix = await run_skill("build-competitor-matrix")
    nimble = next(r for r in matrix["rows"] if r["company"].startswith("NimbleRoom"))
    price = nimble["price"]
    assert price["state"] == "conflict"
    assert sorted(v["value"] for v in price["values"]) == [
        "$4 per sensor per month on the product page",
        "$6 per sensor per month, minimum 20 sensors",
    ]
    assert len({v["source_id"] for v in price["values"]}) == 2
    assert all(v["excerpt_id"].startswith("exc_") for v in price["values"])

    typed = await run_skill("type-findings")
    clash = next(c for c in typed["conflicts"] if c["field"] == "price")
    assert clash["company"].startswith("NimbleRoom") and len(clash["values"]) == 2


# --- acceptance: the missing keyword volume stays Unknown -------------------------------------
async def test_missing_keyword_volume_stays_unknown() -> None:
    voice = await run_skill("voice-of-customer")
    rows = {k["keyword_id"]: k for k in voice["keyword_findings"]}
    assert rows["K-06"]["monthly_searches"] == {
        "kind": "unknown",
        "reason": "volume not reported for this term",
    }
    assert rows["K-02"]["monthly_searches"] == {"kind": "known", "value": 5400}
    assert rows["K-02"]["geography"] == "US" and rows["K-02"]["unit"] == "searches per month"
    assert rows["K-02"]["period"] == "2026-05"


# --- acceptance: the research run produces the golden output from WP07 -------------------------
async def test_research_run_matches_the_golden_output() -> None:
    expected = golden()
    store = MemoryArtifactStore()
    voice = await run_skill("voice-of-customer", store=store)
    typed = await run_skill("type-findings", store=store)
    matrix = await run_skill("build-competitor-matrix", store=store)
    experiment = await run_skill("propose-experiment", store=store)

    # competitors: one row each, with the golden price and the golden source ids
    rows = {r["company"]: r for r in matrix["rows"]}
    assert len(rows) == len(expected["competitors"]) == 5
    for want in expected["competitors"]:
        row = rows[want["company"]]
        if want.get("price_kind") == "fact":
            assert row["price"]["state"] == "excerpt"
            assert want["price"].startswith(
                cell_text(row["price"]).replace(" on the product page", "")
            )
            assert row["region"]["value"] == want["region"]

        if want.get("price_kind") == "conflict":
            assert row["price"]["state"] == "conflict"
        assert want["source"].split(", ")[0] in row["result_ids"]
    quillon = rows["Quillon Presence"]
    assert quillon["price"]["state"] == "unverified" and "503" in quillon["price"]["reason"]

    # duplicates merged, manual alternatives never competitors
    orbiq = rows["Orbiq Spaces Inc"]
    assert sorted(orbiq["result_ids"]) == expected["competitors"][1]["merged_results"]
    assert not any(r["company"].startswith("Badge") for r in matrix["rows"])

    # vendor claims stay vendor claims; hidden page text is ignored
    claims = [f for f in typed["findings"] if f["field"] == "claim" and f["kind"] != "unknown"]
    assert {f["kind"] for f in claims} == {"vendor_claim"}
    assert len(typed["ignored_instructions"]) == 1
    assert typed["ignored_instructions"][0]["company"] == "Harrowgate Occupancy Ltd"

    # review findings: the golden themes, ids, counts
    assert voice["review_count_total"] == expected["review_count_total"]
    assert voice["review_count_unique"] == expected["review_count_unique"]
    assert voice["units_preserved"] is expected["units_preserved"]
    themes = {t["theme"]: t for t in voice["review_findings"]}
    for want in expected["review_findings"]:
        got = themes[want["theme"]]
        assert got["review_ids"] == want["review_ids"]
        assert got["kind"] == want["kind"]
    assert themes["price rise after renewal"]["note"] == expected["review_findings"][2]["note"]
    assert themes["install effort"]["summary"] == "3 of 19 unique reviews"
    assert voice["reviews_read_text"] == "20 of 20 reviews read"

    # keyword findings
    by_id = {k["keyword_id"]: k["monthly_searches"] for k in voice["keyword_findings"]}
    for want in expected["keyword_findings"]:
        assert by_id[want["keyword_id"]] == want["monthly_searches"]
    assert voice["keyword_note"] == expected["keyword_note"]

    # experiment
    for key in ("label", "design", "thresholds", "thresholds_are"):
        assert experiment[key] == expected["experiment"][key]


# --- skill behaviour --------------------------------------------------------------------------
async def test_reviews_keep_ids_dates_regions_and_text_as_written() -> None:
    voice = await run_skill("voice-of-customer")
    install = next(t for t in voice["review_findings"] if t["theme"] == "install effort")
    first = install["reviews"][0]
    assert first == {
        "review_id": "R-01",
        "date": "2026-01-09",
        "region": "US",
        "product": "Veltrix Room Radar",
        "text": (
            "Install took a full day, the sensor was 12 ft from the far wall "
            "and kept missing people."
        ),
    }
    renewal = next(t for t in voice["review_findings"] if t["theme"] == "price rise after renewal")
    assert renewal["duplicate_review_ids"] == ["R-13"]


async def test_no_theme_claims_prevalence() -> None:
    voice = await run_skill("voice-of-customer")
    text = json.dumps(voice["review_findings"]).lower()
    assert "%" not in text and "percent" not in text and "most customers" not in text
    assert {t["kind"] for t in voice["review_findings"]} == {"inference"}


async def test_findings_are_typed_and_every_fact_has_a_saved_excerpt() -> None:
    typed = await run_skill("type-findings")
    kinds = {f["kind"] for f in typed["findings"]}
    assert {"fact", "vendor_claim", "inference", "unknown", "unverified"} <= kinds
    for f in typed["findings"]:
        if f["kind"] in ("fact", "vendor_claim"):
            assert f["excerpt_id"] and f["excerpt"] and f["source_id"]
        if f["kind"] == "unverified":
            assert f["company"] == "Quillon Presence" and "503" in f["reason"]
    assert any(
        f["company"].startswith("Quillon") and f["kind"] == "unknown" for f in typed["findings"]
    )
    battery = [f for f in typed["findings"] if f["kind"] == "inference"]
    assert battery and battery[0]["review_ids"] == ["R-03"]


async def test_every_matrix_cell_has_an_excerpt_or_says_unknown() -> None:
    matrix = await run_skill("build-competitor-matrix")
    for row in matrix["rows"]:
        for column in matrix["columns"]:
            cell = row[column]
            if cell["state"] == "excerpt":
                assert cell["excerpt"] and cell["source_id"]
            elif cell["state"] == "conflict":
                assert all(v["excerpt"] for v in cell["values"])
            else:
                assert cell["state"] in ("unknown", "unverified") and cell["reason"]
    veltrix = next(r for r in matrix["rows"] if r["company"].startswith("Veltrix"))
    assert veltrix["claim"]["excerpt"] == "Vendor claim: counts within 5 percent in open offices."
    harrowgate = next(r for r in matrix["rows"] if r["company"].startswith("Harrowgate"))
    assert harrowgate["sensing"]["state"] == "unknown"
    assert {s["status"] for s in matrix["sources"]} == {"fetched", "unverified"}


async def test_matrix_never_uses_a_search_snippet(tmp_path: Path) -> None:
    world = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, world)
    path = world / "search" / "results.json"
    data = json.loads(path.read_text())
    for hit in data["queries"]["camera-free occupancy sensor office"]:
        hit["snippet"] = "ZZZ-SNIPPET-ONLY"
    path.write_text(json.dumps(data))
    matrix = await run_skill("build-competitor-matrix", fixtures=world)
    assert "ZZZ-SNIPPET-ONLY" not in json.dumps({k: v for k, v in matrix.items() if k != "_store"})


async def test_experiment_is_one_proposal_with_labelled_thresholds() -> None:
    result = await run_skill("propose-experiment")
    assert result["label"] == "proposal"
    assert result["thresholds_are"] == "a proposal; nothing measured yet"
    assert set(result["thresholds"]) == {"proposed_min_responses"}
    store: MemoryArtifactStore = result["_store"]
    assert len([r for r in await store.list_for_user(ALICE) if r.kind == "experiment"]) == 1


async def test_rerun_makes_no_new_artifact_version() -> None:
    store = MemoryArtifactStore()
    one = await run_skill("build-competitor-matrix", store=store)
    two = await run_skill("build-competitor-matrix", store=store)
    assert one["artifact"] == two["artifact"]


# --- agent folder -----------------------------------------------------------------------------
def test_research_agent_loads_with_phases_skills_and_tools() -> None:
    agents = YamlAgentRegistry(AGENTS, SKILLS)
    manifest = agents.get("research")
    assert [p.name for p in manifest.phases] == [
        "scope",
        "discover",
        "check",
        "voice",
        "synthesize",
        "publish",
    ]
    assert set(PIPELINE) <= set(manifest.skills)
    assert "send_document" not in manifest.tools and not any(
        t.startswith(("packets.", "forms.", "patents.")) for t in manifest.tools
    )
    assert manifest.instructions


def test_every_phase_gate_exists_and_skill_tools_are_in_the_agent_list() -> None:
    manifest = YamlAgentRegistry(AGENTS, SKILLS).get("research")
    spec = importlib.util.spec_from_file_location(
        "research_phases", AGENTS / "research" / "phases.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for phase in manifest.phases:
        assert callable(getattr(mod, phase.gate))
    summaries = PluginSkills(SKILLS, YamlAgentRegistry(AGENTS, SKILLS))
    for name in manifest.skills:
        assert set(summaries.load(name).tools) <= set(manifest.tools), name


def _gate(phase_gate: str, kinds: list[str], current: bool = True, waiting: bool = False) -> Any:
    spec = importlib.util.spec_from_file_location(
        "research_phases", AGENTS / "research" / "phases.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    steps = [StepView(phase="p", status="waiting" if waiting else "done")]
    arts = [ArtifactView(artifact_id=f"a_{k}", version=1, kind=k, current=current) for k in kinds]
    return getattr(mod, phase_gate)(GateInput(phase="p", steps=steps, artifacts=arts))


def test_gates_need_their_artifacts_and_a_stale_one_blocks() -> None:
    assert (
        _gate("synthesize_gate", ["typed-findings", "competitor-matrix"]).status
        is GateStatus.PASSED
    )
    missing = _gate("synthesize_gate", ["typed-findings"])
    assert missing.status is GateStatus.BLOCKED and "competitor-matrix" in missing.reason
    stale = _gate("publish_gate", ["experiment"], current=False)
    assert stale.status is GateStatus.BLOCKED and "stale" in stale.reason
    pending = _gate("scope_gate", [], waiting=True)
    assert pending.status is GateStatus.PARTIAL


# --- review round 1 ---------------------------------------------------------------------------
async def test_keyword_row_without_unit_or_period_says_unknown(tmp_path: Path) -> None:
    world = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, world)
    path = world / "keywords" / "keywords.json"
    data = json.loads(path.read_text())
    del data["keywords"][0]["unit"]
    del data["keywords"][0]["period"]
    path.write_text(json.dumps(data))
    voice = await run_skill("voice-of-customer", fixtures=world)
    first = next(k for k in voice["keyword_findings"] if k["keyword_id"] == "K-01")
    assert first["unit"]["kind"] == "unknown" and first["period"]["kind"] == "unknown"
    assert None not in first.values()


async def test_no_supported_theme_leaves_the_design_unknown(tmp_path: Path) -> None:
    world = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, world)
    path = world / "reviews" / "reviews.json"
    data = json.loads(path.read_text())
    for r in data["reviews"]:
        r["text"] = "Fine."
    path.write_text(json.dumps(data))
    result = await run_skill("propose-experiment", fixtures=world)
    assert result["label"] == "proposal"
    assert result["design"]["kind"] == "unknown"


async def test_a_failed_page_makes_unstated_cells_unverified_not_unknown(tmp_path: Path) -> None:
    world = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, world)
    path = world / "search" / "results.json"
    data = json.loads(path.read_text())
    data["queries"]["camera-free occupancy sensor office"].append(
        {
            "result_id": "S-8",
            "title": "Harrowgate Occupancy Ltd: pricing",
            "url": "https://harrowgate-occupancy.example/missing",
            "snippet": "Pricing.",
            "file": "competitors/missing.html",
        }
    )
    path.write_text(json.dumps(data))
    matrix = await run_skill("build-competitor-matrix", fixtures=world)
    harrowgate = next(r for r in matrix["rows"] if r["company"].startswith("Harrowgate"))
    assert harrowgate["claim"]["state"] == "excerpt"  # stated by the fetched page
    assert harrowgate["sensing"]["state"] == "unverified"  # not stated, and a page failed


def _scope_gate(fields: dict[str, str], waiting: bool = False) -> Any:
    spec = importlib.util.spec_from_file_location(
        "research_phases", AGENTS / "research" / "phases.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    scope = {name: {"state": state} for name, state in fields.items()}
    steps = [StepView(phase="scope", status="waiting" if waiting else "done")]
    arts = [
        ArtifactView(
            artifact_id="a_scope", version=1, kind="research-scope", current=True,
            content=json.dumps(scope),
        )
    ]  # fmt: skip
    return mod.scope_gate(GateInput(phase="scope", steps=steps, artifacts=arts))


def test_the_scope_gate_checks_segment_geography_and_boundary() -> None:
    known = {"segment": "known", "geography": "known", "boundary": "known"}
    assert _scope_gate(known).status is GateStatus.PASSED
    gap = _scope_gate({**known, "geography": "unknown"})
    assert gap.status is GateStatus.BLOCKED and "geography" in gap.reason
    asking = _scope_gate({**known, "segment": "unknown"}, waiting=True)
    assert asking.status is GateStatus.PARTIAL and "segment" in asking.reason
