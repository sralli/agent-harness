"""REF18: the welcome card from the manifests, and the run report built from stored records."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel
from tests.support import ALICE, BOB, app_agents
from tests.unit.test_chat_endpoint import Chat, interrupt_of

from harness.adapters.memory import SystemClock
from harness.adapters.plugins.agents import YamlAgentRegistry
from harness.api.agui.seams import CustomSignal
from harness.api.capabilities import Capabilities
from harness.api.legal_boundary import LegalBoundary
from harness.api.report_models import RunReportBody
from harness.api.run_report import RunReport
from harness.api.wiring import BACKEND
from harness.core.changes.tracker import SNAPSHOT_KINDS
from harness.domain.context import StepContext
from harness.domain.decisions import FollowUpOut, ReportOut
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

RESEARCH = "Research who already solves room occupancy sensing."
PATENT = "Review our patent disclosures: which deserve counsel review?"


class FixedModel:
    """Answers the report call with `answer`, or raises when `answer` is None."""

    def __init__(self, answer: ReportOut | None) -> None:
        self.answer = answer
        self.seen: list[dict[str, Any]] = []  # Any: the facts the call was given

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        assert purpose is Purpose.REPORT
        self.seen.append(inputs.facts)
        if self.answer is None:
            raise RuntimeError("the model is down")
        return schema.model_validate(self.answer.model_dump())


def reporter(chat: Chat, model: FixedModel) -> RunReport:
    stack = chat.stack
    return RunReport(
        stack.artifacts,
        stack.steps,
        stack.tool_calls,
        model,
        app_agents(),
        SystemClock(),
        stack.documents,
        LegalBoundary(BACKEND / "skills"),
    )


async def refs_of(chat: Chat) -> list[str]:
    rows = await chat.stack.artifacts.list_for_user(ALICE)
    return [f"{r.artifact_id}@{r.version}" for r in rows if r.kind != "run-report"]


async def report(
    chat: Chat, model: FixedModel, agent: str, run: str = "r-x"
) -> tuple[RunReportBody, list[CustomSignal]]:
    signals = await reporter(chat, model).signals(
        ALICE, "t-x", run, agent, "done", await refs_of(chat)
    )
    ready = next(s for s in signals if s.name == "report.ready")
    return RunReportBody.model_validate(ready.value), signals


async def research_chat() -> Chat:
    chat = Chat()
    await chat.say("t-r", RESEARCH)
    return chat


async def patent_chat() -> Chat:
    chat = Chat()
    interrupt_of(await chat.say("t-p", PATENT))
    return chat


# ---- the welcome card -------------------------------------------------------------------


def test_capabilities_come_from_the_manifests() -> None:
    card = Capabilities(app_agents()).card()
    assert [a.name for a in card.agents] == ["patent", "research"]
    for agent in card.agents:
        assert agent.purpose and 3 <= len(agent.can) <= 5 and 2 <= len(agent.examples) <= 3
    assert card.note


def test_a_plug_in_agent_appears_with_its_examples(tmp_path: Path) -> None:
    agents = tmp_path / "agents"
    shutil.copytree(BACKEND / "agents", agents, ignore=shutil.ignore_patterns("__pycache__"))
    (agents / "scout").mkdir()
    (agents / "scout" / "SKILL.md").write_text("Scout.")
    (agents / "scout" / "phases.py").write_text((agents / "research" / "phases.py").read_text())
    manifest = (agents / "research" / "agent.yaml").read_text()
    manifest = manifest.replace("name: research", "name: scout", 1)
    manifest = manifest.replace(
        "What do customers complain", "Scout the shelves, or what do customers complain"
    )
    (agents / "scout" / "agent.yaml").write_text(manifest)
    card = Capabilities(YamlAgentRegistry(agents, BACKEND / "skills")).card()
    scout = next(a for a in card.agents if a.name == "scout")
    assert scout.title == "Scout"
    assert any(e.startswith("Scout the shelves") for e in scout.examples)


@pytest.mark.asyncio
async def test_hi_gets_a_reply_and_the_capabilities_event() -> None:
    chat = Chat()
    events = await chat.say("t-hi", "hi")
    event = next(e for e in events if e.get("name") == "capabilities")
    assert set(event["value"]) == {"agents", "note"}
    assert {a["name"] for a in event["value"]["agents"]} == {"research", "patent"}
    assert set(event["value"]["agents"][0]) == {"name", "title", "purpose", "can", "examples"}
    assert any(e["type"] == "TEXT_MESSAGE_CONTENT" for e in events)


@pytest.mark.asyncio
async def test_get_agents_serves_the_same_card_to_a_signed_in_user() -> None:
    chat = Chat()
    resp = await chat.http.get("/agents")
    assert resp.status_code == 200
    assert resp.json() == chat.stack.capabilities.value()


# ---- the report: findings from records ---------------------------------------------------


@pytest.mark.asyncio
async def test_research_findings_and_excerpts_come_only_from_saved_artifacts() -> None:
    chat = await research_chat()
    body, _ = await report(chat, FixedModel(None), "research")
    saved = " ".join(a.content for a in await chat.stack.artifacts.list_for_user(ALICE))
    sources = [s for f in body.findings for s in f.sources if s.excerpt]
    assert sources
    for s in sources:
        assert s.excerpt is not None and s.excerpt.rstrip("…") in saved
    assert {f.kind for f in body.findings} >= {"fact", "vendor_claim", "inference", "unknown"}


@pytest.mark.asyncio
async def test_a_conflict_keeps_both_values_visible() -> None:
    body, _ = await report(await research_chat(), FixedModel(None), "research")
    conflict = next(f for f in body.findings if f.kind == "conflict")
    assert "$4 per sensor" in conflict.text and "$6 per sensor" in conflict.text
    assert {s.excerpt for s in conflict.sources} == {
        "Price: $4 per sensor per month on the product page.",
        "Count plan: $6 per sensor per month, minimum 20 sensors.",
    }
    assert all(s.url and s.url.startswith("https://nimbleroom.example/") for s in conflict.sources)


@pytest.mark.asyncio
async def test_a_finding_with_no_excerpt_is_unknown_and_counted() -> None:
    body, _ = await report(await research_chat(), FixedModel(None), "research")
    bare = [f for f in body.findings if not any(s.excerpt for s in f.sources)]
    assert bare and all(f.kind == "unknown" for f in bare)
    assert body.stats.unverified == len([f for f in body.findings if f.unverified]) >= len(bare)
    assert any("Quillon" in f.text and "could not be verified" in f.text for f in bare)


@pytest.mark.asyncio
async def test_patent_report_carries_the_counsel_caveat_and_never_states_patentability() -> None:
    body, _ = await report(await patent_chat(), FixedModel(None), "patent")
    assert any("No legal opinion" in c and "counsel review" in c for c in body.caveats)
    blob = json.dumps(
        [body.overview, [f.text for f in body.findings], [f.model_dump() for f in body.follow_ups]]
    ).lower()
    assert "patentable" not in blob and "infring" not in blob
    assert any(
        f.kind == "conflict" and "Abandoned" in f.text and "pending" in f.text
        for f in body.findings
    )
    inv4 = [f for f in body.findings if f.kind == "unknown" and f.text.startswith("INV-4")]
    assert inv4 and all(
        s.excerpt and s.excerpt.startswith("MISSING") for f in inv4 for s in f.sources
    )
    rec = next(f for f in body.findings if f.text.startswith("INV-1:"))
    assert {s.id for s in rec.sources} >= {"notes/INV-1-self-calibration@2", "SYN-US-4100001"}


@pytest.mark.asyncio
async def test_stats_count_steps_tool_calls_and_outputs() -> None:
    chat = await research_chat()
    run = (await chat.stack.runs.list_for_thread(ALICE, "t-r"))[0].run_id
    refs = await refs_of(chat)
    signals = await reporter(chat, FixedModel(None)).signals(
        ALICE, "t-r", run, "research", "done", refs
    )
    stats = RunReportBody.model_validate(signals[0].value).stats
    assert stats.steps == len(await chat.stack.steps.list_for_run(ALICE, run)) > 0
    assert stats.tool_calls == len(await chat.stack.tool_calls.list_for_run(ALICE, run)) > 0
    assert stats.outputs == len(refs)


# ---- the report: the one follow-up model call ---------------------------------------------


@pytest.mark.asyncio
async def test_the_model_is_given_the_findings_as_facts_and_its_words_are_used() -> None:
    chat = await research_chat()
    answer = ReportOut(
        overview="Prices are shown for four vendors and NimbleRoom conflicts with itself.",
        mentions=["F1"],
        follow_ups=[
            FollowUpOut(
                label="Compare Orbiq and Veltrix pricing by room count",
                prompt="Research how Orbiq and Veltrix pricing compares by room count",
                mentions=["F2"],
            ),
        ],
    )
    model = FixedModel(answer)
    body, _ = await report(chat, model, "research")
    assert body.overview == answer.overview
    assert [f.label for f in body.follow_ups] == ["Compare Orbiq and Veltrix pricing by room count"]
    facts = model.seen[0]
    assert {f["id"] for f in facts["findings"]} == {f.id for f in body.findings}
    assert {a["name"] for a in facts["agents"]} == {"research", "patent"}


@pytest.mark.asyncio
async def test_an_unknown_source_or_finding_id_in_the_model_answer_is_dropped() -> None:
    chat = await research_chat()
    answer = ReportOut(
        overview="NimbleRoom is cheaper (src_deadbeef0000).",
        follow_ups=[
            FollowUpOut(label="Check F99", prompt="Research F99"),
            FollowUpOut(label="Look at the source", prompt="Research it", mentions=["src_nope"]),
            FollowUpOut(
                label="Keep this one", prompt="Research the vendors again", mentions=["F1"]
            ),
        ],
    )
    body, _ = await report(chat, FixedModel(answer), "research")
    assert "src_deadbeef0000" not in body.overview and "cheaper" not in body.overview
    assert [f.label for f in body.follow_ups] == ["Keep this one"]


@pytest.mark.asyncio
async def test_a_patent_overview_that_gives_a_view_on_patentability_is_replaced() -> None:
    chat = await patent_chat()
    answer = ReportOut(overview="INV-1 looks patentable.", follow_ups=[])
    body, _ = await report(chat, FixedModel(answer), "patent")
    assert "patentable" not in body.overview.lower() and "findings" in body.overview
    assert 1 <= len(body.follow_ups) <= 4  # the rule-based ones


@pytest.mark.asyncio
async def test_a_failing_model_falls_back_to_rule_based_text() -> None:
    chat = await research_chat()
    body, signals = await report(chat, FixedModel(None), "research")
    assert body.overview.startswith("Companies already selling it")
    assert 1 <= len(body.follow_ups) <= 4
    assert any("Compare" in f.label and "pricing" in f.label for f in body.follow_ups)
    assert [s.name for s in signals] == ["report.ready", "artifact.saved"]


@pytest.mark.asyncio
async def test_the_fake_model_writes_the_overview_and_keeps_the_suggestions() -> None:
    chat = await research_chat()
    signals = await reporter(chat, chat.stack.graph._reports._model).signals(  # pyright: ignore[reportPrivateUsage,reportArgumentType]
        ALICE, "t-r", "r-fake", "research", "done", await refs_of(chat)
    )
    body = RunReportBody.model_validate(signals[0].value)
    assert body.overview.startswith("Companies already selling it")
    assert body.follow_ups


# ---- the artifact --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_report_is_a_versioned_artifact_made_from_the_runs_outputs() -> None:
    chat = await research_chat()
    refs = await refs_of(chat)
    body, signals = await report(chat, FixedModel(None), "research")
    saved = next(s for s in signals if s.name == "artifact.saved").value
    assert saved["kind"] == "run-report" and saved["name"] == "Run report"
    record = await chat.stack.artifacts.get(ALICE, saved["artifact_id"], saved["version"])
    assert record is not None and RunReportBody.model_validate_json(record.content) == body
    assert {str(i) for i in record.inputs} == set(refs)
    assert [m["id"] for m in saved["made_from"]]
    again, _ = await report(
        chat, FixedModel(None), "research", run="r-y"
    )  # same content: same version
    again_record = await chat.stack.artifacts.get(ALICE, saved["artifact_id"])
    assert again_record is not None and again_record.version == record.version == 1
    assert await chat.stack.artifacts.get(BOB, saved["artifact_id"]) is None


@pytest.mark.asyncio
async def test_a_changed_run_saves_the_next_version() -> None:
    chat = await research_chat()
    body, signals = await report(chat, FixedModel(None), "research")
    saved = next(s for s in signals if s.name == "artifact.saved").value
    changed = ReportOut(overview="A different overview of the same findings.", follow_ups=[])
    await report(chat, FixedModel(changed), "research", run="r-z")
    latest = await chat.stack.artifacts.get(ALICE, saved["artifact_id"])
    assert latest is not None and latest.version == 2


def test_a_run_report_is_a_snapshot_a_change_does_not_make_stale() -> None:
    assert "run-report" in SNAPSHOT_KINDS


@pytest.mark.asyncio
async def test_a_run_with_nothing_found_has_no_report() -> None:
    chat = Chat()
    signals = await reporter(chat, FixedModel(None)).signals(
        ALICE, "t", "r", "research", "done", []
    )
    assert signals == []
    assert (
        await reporter(chat, FixedModel(None)).signals(ALICE, "t", "r", "other", "done", []) == []
    )


@pytest.mark.asyncio
async def test_the_chat_turn_streams_its_answer_before_the_report() -> None:
    chat = Chat()
    events = await chat.say("t-s", RESEARCH)
    names = [e.get("name") for e in events if e["type"] == "CUSTOM"]
    assert "report.ready" in names and names.index("table.competitors") < names.index(
        "report.ready"
    )
    contents = [e for e in events if e["type"] == "TEXT_MESSAGE_CONTENT"]
    assert len({e["messageId"] for e in contents}) == 1 and len(contents) >= 10
    text = "".join(e["delta"] for e in contents)
    ready = next(e for e in events if e.get("name") == "report.ready")["value"]
    assert text == ready["overview"] and "[1]" in text and "F1" not in text
    assert events.index(next(e for e in events if e.get("name") == "report.ready")) < [
        e["type"] for e in events
    ].index("TEXT_MESSAGE_START")  # the details come first, so every [n] has its target
    assert set(ready) == {
        "title",
        "agent",
        "overview",
        "findings",
        "stats",
        "follow_ups",
        "caveats",
        "citations",
    }
    assert {c["n"] for c in ready["citations"]} == set(range(1, len(ready["citations"]) + 1))
    assert all(f"[{c['n']}]" in text for c in ready["citations"])


@pytest.mark.asyncio
async def test_the_patent_report_shows_before_the_selection_card() -> None:
    chat = Chat()
    events = await chat.say("t-ps", PATENT)
    names = [e.get("name") for e in events if e["type"] == "CUSTOM"]
    assert names.index("table.recommendations") < names.index("report.ready")
    assert events[-1]["type"] == "RUN_FINISHED" and events[-1]["outcome"]["type"] == "interrupt"
