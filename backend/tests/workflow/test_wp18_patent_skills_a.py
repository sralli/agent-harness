"""WP18 acceptance tests: the four patent skills, run in the sandbox over the fixture tools."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from tests.support import make_ctx

from harness.adapters.memory import MemoryArtifactStore, SystemClock
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools import FaultSwitches, FixtureToolbox, build_toolbox
from harness.domain.results import Limits
from harness.domain.types import CodeRunStatus

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
CLAIM = (
    "1. A method of coordinating sensors with XOR-masked occupancy bitmaps, a rotating "
    "per-day key, and a gateway that subtracts overlap-cell duplicates."
)
SKILLS = Path(__file__).resolve().parents[2] / "skills"
CTX = make_ctx(agent="patent")
LIMITS = Limits(max_sdk_calls=60, wall_seconds=30, cpu_seconds=20)
TOOLS = (
    "docs.list",
    "docs.read",
    "patents.search",
    "patents.family",
    "patents.fetch",
    "artifacts.save",
)
SDK = [
    "harness_sdk",
    "harness_sdk.docs",
    "harness_sdk.patents",
    "harness_sdk.artifacts",
]


@pytest.fixture
def world_dir(tmp_path: Path) -> Path:
    dest = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, dest)
    return dest


@pytest.fixture
def toolbox(world_dir: Path) -> FixtureToolbox:
    return build_toolbox(world_dir, MemoryArtifactStore(), SystemClock(), FaultSwitches())


async def run_skill(toolbox: FixtureToolbox, name: str) -> dict[str, Any]:
    code = (SKILLS / name / "scripts" / "run.py").read_text()
    result = await SubprocessSandbox(toolbox).run(CTX, code, SDK, LIMITS, TOOLS)
    assert result.status is CodeRunStatus.OK, result.error
    assert result.result is not None
    out: dict[str, Any] = json.loads(result.result)
    return out


async def saved(toolbox: FixtureToolbox, artifact_id: str) -> dict[str, Any]:
    got = await toolbox.call(CTX, "artifacts.get", {"artifact_id": artifact_id})
    content: dict[str, Any] = json.loads(got.data["content"])
    return content


async def test_gap_question_not_invented(toolbox: FixtureToolbox) -> None:
    out = await run_skill(toolbox, "gap-questions")
    assert out["questions"] == [
        ["INV-4", "interval step rule"],
        ["INV-4", "threshold that triggers the fast rate"],
    ]
    content = await saved(toolbox, out["artifact_id"])
    for q in content["questions"]:
        assert q["candidate"] == "INV-4" and q["field"] and q["ask_of"] == "Tobias Quenby"
        assert q["answer"]["kind"] == "unknown"  # a question, never a guess
    intake = await run_skill(toolbox, "invention-intake")
    inv4 = next(r for r in intake["records"] if r["invention_id"] == "INV-4")
    assert inv4["unknowns"] == 2


async def test_intake_extracts_all_four_inventions(toolbox: FixtureToolbox) -> None:
    out = await run_skill(toolbox, "invention-intake")
    assert [r["invention_id"] for r in out["records"]] == ["INV-1", "INV-2", "INV-3", "INV-4"]
    got = await toolbox.call(
        CTX, "artifacts.get", {"artifact_id": out["records"][0]["artifact_id"]}
    )
    rec = json.loads(got.data["content"])
    assert rec["problem"] and "histogram" in rec["mechanism"] and rec["alternatives"]
    assert [c["name"] for c in rec["contributors"]] == ["Maren Oyelaran", "Tobias Quenby"]
    assert [d["disclosure_id"] for d in rec["disclosures"]] == ["D-2"]
    no_disclosure = json.loads(
        (
            await toolbox.call(
                CTX, "artifacts.get", {"artifact_id": out["records"][1]["artifact_id"]}
            )
        ).data["content"]
    )
    assert no_disclosure["disclosures"] == []  # none recorded, not invented


async def test_two_member_family_stays_one_with_both_statuses(toolbox: FixtureToolbox) -> None:
    out = await run_skill(toolbox, "prior-art-search")
    assert sorted(out["families"]) == ["SYN-FAM-A", "SYN-FAM-B", "SYN-FAM-C", "SYN-FAM-D"]
    assert out["families"]["SYN-FAM-A"] == ["SYN-US-1100001", "SYN-EP-1100002"]
    fam = next(
        f
        for f in (await saved(toolbox, out["artifact_id"]))["families"]
        if f["family_id"] == "SYN-FAM-A"
    )
    us, ep = fam["members"]
    assert (us["status_wording"], ep["status_wording"]) == ("Application pending", "Granted")
    assert any("Abandoned" in r for r in us["status_records"]) and us["status_conflict"]
    assert (
        us["independent_claims"] != ep["independent_claims"]
        and "walk test" in us["independent_claims"][0]
    )
    assert {d["field"] for d in fam["differences"]} >= {"independent_claims", "status_wording"}


async def test_no_cell_says_absent_without_a_reviewed_scope(toolbox: FixtureToolbox) -> None:
    out = await run_skill(toolbox, "feature-matrix")
    rows = (await saved(toolbox, out["artifact_id"]))["rows"]
    assert {r["invention_id"] for r in rows} == {"INV-1", "INV-2", "INV-3", "INV-4"}
    states = set()
    for row in rows:
        assert set(row["cells"]) == {"SYN-FAM-A", "SYN-FAM-B", "SYN-FAM-C", "SYN-FAM-D"}
        for c in row["cells"].values():
            states.add(c["state"])
            assert c["state"] in {
                "disclosed",
                "not_found_in_text_reviewed",
                "unclear",
            }
            assert c["excerpt"]
            if c["state"] == "not_found_in_text_reviewed":
                assert c["scope"]["publications"] and c["scope"]["parts_read"]
    assert "not_found_in_text_reviewed" in states and "disclosed" in states
    unknown = [r for r in rows if r["feature"].endswith(": Unknown")]
    assert unknown and all(c["state"] == "unclear" for r in unknown for c in r["cells"].values())
    # only the cell labels are ours; excerpts quote the sources, which may use the word
    labels = [(c["state"], c.get("reason", "")) for r in rows for c in r["cells"].values()]
    assert "absent" not in json.dumps(labels).lower()


async def test_changed_fixture_changes_the_matrix(world_dir: Path, toolbox: FixtureToolbox) -> None:
    pubs = json.loads((world_dir / "patents" / "publications.json").read_text())
    pubs["publications"][2]["independent_claims"] = [CLAIM]
    before = await run_skill(toolbox, "feature-matrix")
    (world_dir / "patents" / "publications.json").write_text(json.dumps(pubs))
    after = await run_skill(toolbox, "feature-matrix")
    assert before["artifact_id"] == after["artifact_id"] and before["version"] != after["version"]


@pytest.mark.parametrize(
    "name", ["invention-intake", "gap-questions", "prior-art-search", "feature-matrix"]
)
def test_skill_declares_only_tools_it_uses(name: str) -> None:
    head = (SKILLS / name / "SKILL.md").read_text().split("---")[1]
    code = (SKILLS / name / "scripts" / "run.py").read_text()
    declared = next(line for line in head.splitlines() if line.startswith("tools:"))
    for tool in declared.removeprefix("tools:").strip(" []").split(", "):
        group, op = tool.split(".")
        assert f"{group}.{op}(" in code, tool


async def test_failed_fetch_is_unverified_not_empty(world_dir: Path) -> None:
    faults = FaultSwitches(timeout_tools={"patents.fetch"})
    box = build_toolbox(world_dir, MemoryArtifactStore(), SystemClock(), faults)
    out = await run_skill(box, "prior-art-search")
    members = [m for f in (await saved(box, out["artifact_id"]))["families"] for m in f["members"]]
    assert members and all(m["fetched"]["kind"] == "unverified" for m in members)
    assert all("independent_claims" not in m for m in members)
    matrix = await run_skill(box, "feature-matrix")  # nothing reviewed: the failure is recorded
    assert sorted(matrix["families"]) == ["SYN-FAM-A", "SYN-FAM-B", "SYN-FAM-C", "SYN-FAM-D"]
    assert matrix["unverified_publications"]["SYN-FAM-A"] == ["SYN-US-1100001", "SYN-EP-1100002"]
    content = await saved(box, matrix["artifact_id"])
    assert content["unverified_publications"] == matrix["unverified_publications"]
    known = [r for r in content["rows"] if not r["feature"].endswith(": Unknown")]
    cells = [c for r in known for c in r["cells"].values()]
    assert cells and all(c["state"] == "unverified" for c in cells)


async def test_missing_author_is_unknown_not_a_made_up_name(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    note = world_dir / "notes" / "INV-4-battery-saving-sampling.md"
    note.write_text(note.read_text().replace("Author: Tobias Quenby. Date: 2026-05-02. ", ""))
    out = await run_skill(toolbox, "gap-questions")
    questions = (await saved(toolbox, out["artifact_id"]))["questions"]
    assert questions and all(q["ask_of"]["kind"] == "unknown" for q in questions)
