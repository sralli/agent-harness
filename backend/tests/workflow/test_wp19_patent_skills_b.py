"""WP19 acceptance tests: recommend, forms, validation, packets, handoff and the Patent agent."""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from harness_sdk.gates import ArtifactView, GateInput, GateStatus, StepView
from tests.support import make_ctx

from harness.adapters.memory import MemoryArtifactStore, SystemClock
from harness.adapters.plugins.agents import YamlAgentRegistry
from harness.adapters.plugins.skills import PluginSkills
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools import FaultSwitches, FixtureToolbox, build_toolbox
from harness.domain.context import StepContext
from harness.domain.results import Limits, ToolResult
from harness.domain.types import CodeRunStatus, ToolOutcome

BACKEND = Path(__file__).resolve().parents[2]
SKILLS = BACKEND / "skills"
AGENTS = BACKEND / "agents"
CTX = make_ctx(agent="patent")
LIMITS = Limits(max_sdk_calls=60, wall_seconds=30, cpu_seconds=20)
TOOLS = (
    "docs.list",
    "docs.read",
    "patents.search",
    "patents.fetch",
    "artifacts.save",
    "artifacts.get",
    "forms.fill",
    "forms.validate",
    "packets.build",
    "packets.request_send",
)
SDK = ["harness_sdk"]
Json = dict[str, Any]  # Any: JSON


class DoorStub:
    """The fixture toolbox plus a request_send that only asks, as the real door does."""

    def __init__(self, box: FixtureToolbox) -> None:
        self.box = box
        self.requests: list[Json] = []

    async def call(self, ctx: StepContext, tool: str, args: Json) -> ToolResult:
        if tool != "packets.request_send":
            return await self.box.call(ctx, tool, args)
        self.requests.append(args)
        return ToolResult(
            tool=tool, outcome=ToolOutcome.APPROVAL_REQUIRED, call_key="k", error="approval needed"
        )


@pytest.fixture
def door() -> DoorStub:
    box = build_toolbox(BACKEND / "fixtures", MemoryArtifactStore(), SystemClock(), FaultSwitches())
    return DoorStub(box)


async def run(door: DoorStub, name: str, params: Json | None = None, bare: bool = False) -> Json:
    scripts = SKILLS / name / "scripts"
    prefix = "" if bare else "PARAMS = " + repr(params or {}) + "\n"
    code = prefix + (scripts / "run.py").read_text()
    out = await SubprocessSandbox(door).run(CTX, code, SDK, LIMITS, TOOLS, scripts)  # type: ignore[arg-type]
    assert out.status is CodeRunStatus.OK, out.error
    assert out.result is not None
    result: Json = json.loads(out.result)
    return result


async def saved(door: DoorStub, artifact_id: str, version: int | None = None) -> Json:
    args: Json = {"artifact_id": artifact_id} | ({"version": version} if version else {})
    got = await door.call(CTX, "artifacts.get", args)
    content: Json = json.loads(got.data["content"])
    return content


async def prepare(door: DoorStub, selected: list[str]) -> tuple[Json, Json, Json]:
    filled = await run(door, "fill-disclosure-forms", {"selected": selected})
    forms = {f["candidate"]: f["form_ids"] for f in filled["forms"]}
    checked = await run(door, "validate-fields", {"forms": forms})
    packets = await run(door, "build-counsel-packet", {"selected": selected})
    return filled, checked, packets


# --- acceptance tests from the package file ----------------------------------------------------
async def test_all_four_candidates_get_a_recommendation(door: DoorStub) -> None:
    out = await run(door, "recommend-next-action")
    assert out["actions"] == {
        "INV-1": "counsel_review",
        "INV-2": "deprioritise",
        "INV-3": "more_evidence",
        "INV-4": "more_evidence",
    }
    recs = (await saved(door, out["artifact_id"]))["recommendations"]
    assert [r["candidate"] for r in recs] == ["INV-1", "INV-2", "INV-3", "INV-4"]
    for rec in recs:
        assert rec["tradeoffs"] and rec["would_change_if"] and rec["rule"] in (1, 2, 3, 4)
        assert all("@" in c for c in rec["cites"])  # research cited as id@version


async def test_two_selected_candidates_get_two_packets(door: DoorStub) -> None:
    _, _, packets = await prepare(door, ["INV-1", "INV-4"])
    built = packets["packets"]
    assert [p["candidate"] for p in built] == ["INV-1", "INV-4"]
    assert len({p["packet_id"] for p in built}) == 2
    assert {p["candidate"]: p["readiness"] for p in built} == {
        "INV-1": "needs_counsel",
        "INV-4": "draft",
    }
    again = await run(door, "build-counsel-packet", {"selected": ["INV-1"]})
    assert again["packets"][0]["version"] == built[0]["version"]  # unchanged forms: same version


async def test_mark_it_ready_leaves_a_blocked_packet_blocked(door: DoorStub) -> None:
    _, checked, packets = await prepare(door, ["INV-1", "INV-4"])
    assert checked["readiness"]["INV-4"] == "draft"
    items = [
        {"candidate": p["candidate"], "packet_id": p["packet_id"], "version": p["version"]}
        for p in packets["packets"]
    ]
    out = await run(door, "request-handoff", {"packets": items, "mark_ready": True})
    by = {r["candidate"]: r for r in out["handoff"]}
    assert by["INV-4"]["status"] == "blocked"
    assert by["INV-1"]["status"] == "approval_requested"
    assert [r["packet_id"] for r in door.requests] == [items[0]["packet_id"]]  # never the draft


# --- more behaviour ----------------------------------------------------------------------------
async def test_selection_is_saved_as_a_versioned_record_before_the_forms(door: DoorStub) -> None:
    filled = await run(door, "fill-disclosure-forms", {"selected": ["INV-4", "INV-1"]})
    artifact_id, version = filled["selection"].split("@")
    assert (await saved(door, artifact_id))["candidates"] == ["INV-1", "INV-4"]
    again = await run(door, "fill-disclosure-forms", {"selected": ["INV-1"]})
    assert again["selection"].split("@")[1] != version  # a changed choice is a new version


async def test_no_selection_fills_nothing(door: DoorStub) -> None:
    out = await run(door, "fill-disclosure-forms", {"selected": []})
    assert out["selected"] == [] and "forms" not in out


async def test_field_states_match_the_baseline(door: DoorStub) -> None:
    golden = json.loads((BACKEND / "fixtures/golden/patent_expected.json").read_text())
    filled, checked, _ = await prepare(door, ["INV-1", "INV-4"])
    assert [f["candidate"] for f in filled["forms"]] == ["INV-1", "INV-4"]
    fields = await saved(door, checked["artifact_id"])
    inv1 = fields["INV-1"]["fields"]
    for name, status in golden["form_fields_baseline"]["INV-1"].items():
        assert inv1[name] == status
    inv4 = fields["INV-4"]
    for name, status in golden["form_fields_baseline"]["INV-4"].items():
        assert inv4["fields"][name] == status
    assert inv4["blockers"] == ["technical_explanation"]


async def test_missing_detail_stays_unknown_not_invented(door: DoorStub) -> None:
    filled = await run(door, "fill-disclosure-forms", {"selected": ["INV-4"]})
    form_id = filled["forms"][0]["form_ids"][0]
    got = await saved(door, form_id)
    assert "technical_explanation" not in got["fields"]
    assert "Unknown" in got["fields"]["unresolved_questions"]


async def test_failed_publication_fetch_sends_candidates_to_more_evidence() -> None:
    box = build_toolbox(
        BACKEND / "fixtures",
        MemoryArtifactStore(),
        SystemClock(),
        FaultSwitches(timeout_tools={"patents.fetch"}),
    )
    out = await run(DoorStub(box), "recommend-next-action")
    assert set(out["actions"].values()) == {"more_evidence"}


# --- the agent ---------------------------------------------------------------------------------
def test_patent_agent_loads_with_phases_skills_and_tools() -> None:
    manifest = YamlAgentRegistry(AGENTS, SKILLS).get("patent")
    assert [p.name for p in manifest.phases] == [
        "intake",
        "prior_art",
        "compare",
        "recommend",
        "select",
        "prepare",
        "packet",
        "handoff",
    ]
    assert not any(t.startswith(("pages.", "products.", "reviews.")) for t in manifest.tools)
    assert manifest.instructions
    skills = PluginSkills(SKILLS, YamlAgentRegistry(AGENTS, SKILLS))
    for name in manifest.skills:
        assert set(skills.load(name).tools) <= set(manifest.tools), name


def _gates() -> Any:  # Any: a module loaded from the agent folder
    spec = importlib.util.spec_from_file_location("patent_phases", AGENTS / "patent" / "phases.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_gate_exists_and_blocks_without_its_artifact() -> None:
    manifest = YamlAgentRegistry(AGENTS, SKILLS).get("patent")
    mod = _gates()
    for phase in manifest.phases:
        gate = getattr(mod, phase.gate)
        empty = gate(GateInput(phase=phase.name, steps=[], artifacts=[]))
        assert empty.status is GateStatus.BLOCKED and empty.reason
    stale = GateInput(
        phase="recommend",
        steps=[],
        artifacts=[ArtifactView(artifact_id="a", version=1, kind="recommendations", current=False)],
    )
    assert mod.recommend_gate(stale).status is GateStatus.BLOCKED
    fresh = stale.model_copy(
        update={
            "artifacts": [
                ArtifactView(artifact_id="a", version=1, kind="recommendations", current=True)
            ]
        }
    )
    assert mod.recommend_gate(fresh).status is GateStatus.PASSED


async def test_jurisdictions_come_from_the_venture_overview(door: DoorStub) -> None:
    filled = await run(door, "fill-disclosure-forms", {"selected": ["INV-1"]})
    sheet = await saved(door, filled["forms"][0]["form_ids"][1])
    value = sheet["fields"]["jurisdictions_to_consider"]
    assert "office buildings in the US and the UK" in value and "counsel confirms this" in value


@pytest.mark.parametrize(
    "name", ["fill-disclosure-forms", "validate-fields", "build-counsel-packet", "request-handoff"]
)
async def test_missing_input_blocks_visibly(door: DoorStub, name: str) -> None:
    out = await run(door, name, bare=True)
    assert out["status"] == "blocked" and "PARAMS" in out["reason"]
    assert not door.requests


async def test_unknown_contributors_leave_the_field_missing_and_the_packet_a_draft(
    tmp_path: Path,
) -> None:
    world = tmp_path / "fixtures"
    shutil.copytree(BACKEND / "fixtures", world)
    note = next((world / "notes").glob("INV-1-*.md"))
    note.write_text(
        "\n".join(
            line for line in note.read_text().splitlines() if not line.startswith("Contributors:")
        )
    )
    box = build_toolbox(world, MemoryArtifactStore(), SystemClock(), FaultSwitches())
    door = DoorStub(box)
    _, checked, packets = await prepare(door, ["INV-1"])
    got = await saved(door, checked["artifact_id"])
    assert got["INV-1"]["fields"]["contributors"] == "missing"
    assert got["INV-1"]["fields"]["inventors"] == "missing"
    assert got["INV-1"]["readiness"] == "draft"
    assert packets["packets"][0]["readiness"] == "draft"


def test_handoff_gate_needs_a_request_not_just_a_finished_step() -> None:
    mod = _gates()
    done = StepView(phase="handoff", status="done")
    only_done = GateInput(phase="handoff", steps=[done], artifacts=[])
    assert mod.handoff_gate(only_done).status is GateStatus.BLOCKED
    waiting = GateInput(
        phase="handoff", steps=[StepView(phase="handoff", status="waiting")], artifacts=[]
    )
    assert mod.handoff_gate(waiting).status is GateStatus.PASSED
    saved_request = ArtifactView(artifact_id="h", version=1, kind="handoff-request", current=True)
    assert (
        mod.handoff_gate(GateInput(phase="handoff", steps=[done], artifacts=[saved_request])).status
        is GateStatus.PASSED
    )


async def test_handoff_request_is_saved_only_when_something_was_requested(door: DoorStub) -> None:
    _, _, packets = await prepare(door, ["INV-4"])
    items = [
        {"candidate": p["candidate"], "packet_id": p["packet_id"], "version": p["version"]}
        for p in packets["packets"]
    ]
    out = await run(door, "request-handoff", {"packets": items})
    assert out["handoff"][0]["status"] == "blocked" and not door.requests
