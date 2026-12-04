"""R27: the Patent recommendation cites the user's Research outputs by id and version."""

from __future__ import annotations

import json

from tests.support import ALICE, BOB
from tests.unit.test_chat_endpoint import Chat, interrupt_of

from harness.domain.records import ArtifactRecord
from harness.domain.types import VersionRef

RESEARCH = "Research who already solves room occupancy sensing."
PATENT = "Review our patent disclosures: which deserve counsel review?"


def latest(rows: list[ArtifactRecord], kind: str) -> ArtifactRecord:
    return max((r for r in rows if r.kind == kind), key=lambda r: r.version)


async def test_the_recommendation_cites_the_research_run_by_id_and_version() -> None:
    chat = Chat()
    await chat.say("t-r", RESEARCH)
    interrupt_of(await chat.say("t-p", PATENT))
    rows = await chat.stack.artifacts.list_for_user(ALICE)
    matrix, findings = latest(rows, "competitor-matrix"), latest(rows, "typed-findings")
    rec = latest(rows, "recommendations")
    body = json.loads(rec.content)
    cited = [f"{matrix.artifact_id}@{matrix.version}", f"{findings.artifact_id}@{findings.version}"]
    assert sorted(body["research_refs"]) == sorted(cited)
    assert all(sorted(r["research_refs"]) == sorted(cited) for r in body["recommendations"])
    assert "not proof of technical novelty" in body["research_note"]
    assert "research" not in body  # nothing is unknown here
    # the lineage covers them, so a change to the research reaches the recommendation
    assert VersionRef(id=matrix.artifact_id, version=matrix.version) in rec.inputs
    assert VersionRef(id=findings.artifact_id, version=findings.version) in rec.inputs


async def test_with_no_research_run_the_recommendation_says_unknown_and_still_runs() -> None:
    chat = Chat()
    chat.user = BOB  # a person who never ran Research
    interrupt_of(await chat.say("t-p2", PATENT))
    rec = latest(await chat.stack.artifacts.list_for_user(BOB), "recommendations")
    body = json.loads(rec.content)
    assert body["research_refs"] == []
    assert body["research"]["kind"] == "unknown"
    assert "not proof of technical novelty" in body["research_note"]
    assert {r["action"] for r in body["recommendations"]}  # the advice is still there
