"""WP08 acceptance tests: fixture tools."""

from __future__ import annotations

import json
from pathlib import Path

from tests.support import BOB, make_ctx

from harness.adapters.tools import FaultSwitches, FixtureToolbox
from harness.domain.types import ToolOutcome

CTX = make_ctx(agent="research")
PCTX = make_ctx(agent="patent")

ALL_READS = [
    ("docs.list", {"query": "price"}),
    ("docs.read", {"id": "brief"}),
    ("products.search", {"query": "radar"}),
    ("pages.fetch", {"url": "https://alpha.example/pricing"}),
    ("companies.resolve", {"names": ["Alpha Corporation", "alpha corp.", "Beta Ltd"]}),
    ("reviews.query", {"query": "battery"}),
    ("keywords.query", {"query": "sensor"}),
    ("patents.search", {"query": "radar"}),
    ("patents.fetch", {"id": "SYN-1"}),
    ("patents.family", {"id": "SYN-2"}),
]


async def test_same_inputs_give_same_outputs(world_dir: Path, toolbox: FixtureToolbox) -> None:
    for tool, args in ALL_READS:
        first = await toolbox.call(CTX, tool, args)
        second = await toolbox.call(CTX, tool, args)
        assert first.outcome is ToolOutcome.OK, (tool, first.error)
        assert first == second, tool


async def test_replacing_a_fixture_file_changes_the_next_output(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    before = await toolbox.call(CTX, "docs.read", {"id": "pricing"})
    (world_dir / "docs" / "pricing.md").write_text("SYNTHETIC. Sensors now cost 150 USD.")
    after = await toolbox.call(CTX, "docs.read", {"id": "pricing"})
    assert before.data != after.data
    assert "150" in after.data["text"]
    (world_dir / "pages" / "alpha.html").write_text("SYNTHETIC. New page.")
    page = await toolbox.call(CTX, "pages.fetch", {"url": "https://alpha.example/pricing"})
    assert page.data["text"] == "SYNTHETIC. New page."


async def test_failing_page_is_a_typed_failure(toolbox: FixtureToolbox) -> None:
    r = await toolbox.call(CTX, "pages.fetch", {"url": "https://beta.example/about"})
    assert r.outcome is ToolOutcome.FAILED and r.error


async def test_duplicate_companies_merge(toolbox: FixtureToolbox) -> None:
    r = await toolbox.call(
        CTX, "companies.resolve", {"names": ["Alpha Corporation", "ALPHA CORP.", "Beta Ltd"]}
    )
    assert r.data["companies"] == ["Alpha Corp", "Beta Ltd"]


async def test_patent_ids_statuses_and_families(toolbox: FixtureToolbox) -> None:
    fam = await toolbox.call(PCTX, "patents.family", {"id": "SYN-1"})
    assert [(i["id"], i["status"]) for i in fam.data["items"]] == [
        ("SYN-1", "granted"),
        ("SYN-2", "pending"),
    ]
    doc = await toolbox.call(PCTX, "patents.fetch", {"id": "SYN-1"})
    assert "Independent claims" in doc.data["text"]


async def test_excerpt_must_match_source_byte_for_byte(toolbox: FixtureToolbox) -> None:
    page = await toolbox.call(CTX, "pages.fetch", {"url": "https://alpha.example/pricing"})
    sid = page.data["source_id"]
    ok = await toolbox.call(CTX, "evidence.excerpt", {"source_id": sid, "quote": "99 USD"})
    bad = await toolbox.call(CTX, "evidence.excerpt", {"source_id": sid, "quote": "98 USD"})
    assert ok.outcome is ToolOutcome.OK and bad.outcome is ToolOutcome.FAILED


async def test_artifacts_version_and_stay_per_user(toolbox: FixtureToolbox) -> None:
    a = await toolbox.call(CTX, "artifacts.save", {"kind": "matrix", "content": "one"})
    same = await toolbox.call(CTX, "artifacts.save", {"kind": "matrix", "content": "one"})
    b = await toolbox.call(CTX, "artifacts.save", {"kind": "matrix", "content": "two"})
    assert (a.data["version"], same.data["version"], b.data["version"]) == (1, 1, 2)
    got = await toolbox.call(CTX, "artifacts.get", {"artifact_id": a.data["artifact_id"]})
    assert got.data["content"] == "two"
    other = make_ctx(agent="research", user=BOB)
    stolen = await toolbox.call(other, "artifacts.get", {"artifact_id": a.data["artifact_id"]})
    assert stolen.outcome is ToolOutcome.FAILED


async def test_forms_and_packet_readiness_computed_in_code(toolbox: FixtureToolbox) -> None:
    d = await toolbox.call(
        PCTX, "forms.fill", {"form": "disclosure:c1", "fields": {"title": "T", "inventors": "A"}}
    )
    v = await toolbox.call(PCTX, "forms.validate", {"id": d.data["form_id"]})
    assert v.data["status"] == {
        "title": "complete",
        "inventors": "complete",
        "legal_opinion": "needs_counsel",
    }
    ws = {"form": "worksheet:c1", "fields": {"jurisdiction": "US"}}
    await toolbox.call(PCTX, "forms.fill", ws)
    p = await toolbox.call(PCTX, "packets.build", {"candidate": "c1"})
    got = await toolbox.call(PCTX, "artifacts.get", {"artifact_id": p.data["artifact_id"]})
    body = json.loads(got.data["content"])
    assert body["readiness"] == "draft"  # priority_date is missing; nobody can force it
    bad = await toolbox.call(PCTX, "forms.fill", {"form": "disclosure", "fields": {"nope": "x"}})
    assert bad.outcome is ToolOutcome.FAILED
    unfilled = await toolbox.call(PCTX, "packets.build", {"candidate": "other"})
    assert unfilled.outcome is ToolOutcome.FAILED


async def test_timeout_fault_and_bad_input(toolbox: FixtureToolbox, faults: FaultSwitches) -> None:
    faults.timeout_tools.add("docs.read")
    assert (await toolbox.call(CTX, "docs.read", {"id": "brief"})).outcome is ToolOutcome.TIMEOUT
    faults.timeout_tools.clear()
    assert (await toolbox.call(CTX, "docs.list", {"nope": 1})).outcome is ToolOutcome.FAILED
    assert (await toolbox.call(CTX, "docs.read", {"id": "missing"})).outcome is ToolOutcome.FAILED
