"""WP08 acceptance tests: fixture tools over backend/fixtures (the WP07 world)."""

from __future__ import annotations

import json
from pathlib import Path

from tests.support import BOB, make_ctx

from harness.adapters.tools import FaultSwitches, FixtureToolbox
from harness.domain.types import ToolOutcome

CTX = make_ctx(agent="research")
PCTX = make_ctx(agent="patent")
NIMBLE = "https://nimbleroom.example/pricing"

ALL_READS = [
    ("docs.list", {"query": "calibration"}),
    ("docs.read", {"id": "notes/INV-1-self-calibration"}),
    ("products.search", {"query": "radar"}),
    ("pages.fetch", {"url": NIMBLE}),
    ("companies.resolve", {"names": ["Orbiq Spaces Inc", "OrbiQ Space Analytics", "Veltrix"]}),
    ("reviews.query", {"query": "battery"}),
    ("keywords.query", {"query": "occupancy"}),
    ("patents.search", {"query": "radar"}),
    ("patents.fetch", {"id": "SYN-US-1100001"}),
    ("patents.family", {"id": "SYN-EP-1100002"}),
]


async def test_same_inputs_give_same_outputs(toolbox: FixtureToolbox) -> None:
    for tool, args in ALL_READS:
        first = await toolbox.call(CTX, tool, args)
        second = await toolbox.call(CTX, tool, args)
        assert first.outcome is ToolOutcome.OK, (tool, first.error)
        assert first.data, tool  # the fixtures actually answer
        assert first == second, tool


async def test_replacing_a_fixture_file_changes_the_next_output(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    before = await toolbox.call(CTX, "pages.fetch", {"url": NIMBLE})
    page = world_dir / "competitors" / "nimbleroom_pricing.html"
    page.write_text("<!-- SYNTHETIC --><p>Count plan: $9 per sensor per month.</p>")
    after = await toolbox.call(CTX, "pages.fetch", {"url": NIMBLE})
    assert "$9" in after.data["text"] and before.data != after.data
    assert before.data["content_hash"] != after.data["content_hash"]


async def test_reviews_and_keywords_keep_ids_dates_geography_units(
    toolbox: FixtureToolbox,
) -> None:
    reviews = (await toolbox.call(CTX, "reviews.query", {"query": ""})).data["items"]
    assert reviews
    for r in reviews:
        assert r["review_id"] and r["date"] and r["region"] and r["units_in_text"]
    by_id = {r["review_id"]: r for r in reviews}
    assert by_id["R-03"]["region"] == "UK" and by_id["R-01"]["date"] == "2026-01-09"
    keywords = (await toolbox.call(CTX, "keywords.query", {"query": ""})).data["items"]
    k1 = next(k for k in keywords if k["keyword_id"] == "K-01")
    assert (k1["monthly_searches"], k1["unit"], k1["geography"], k1["period"]) == (
        {"kind": "known", "value": 1900},
        "searches per month",
        "US",
        "2026-05",
    )


async def test_missing_keyword_volume_is_unknown_not_a_string_or_zero(
    toolbox: FixtureToolbox,
) -> None:
    rows = (await toolbox.call(CTX, "keywords.query", {"query": "mmwave"})).data["items"]
    volume = rows[0]["monthly_searches"]
    assert volume["kind"] == "unknown" and volume["reason"]


async def test_duplicate_company_merges(toolbox: FixtureToolbox) -> None:
    r = await toolbox.call(
        CTX,
        "companies.resolve",
        {"names": ["Orbiq Spaces Inc", "OrbiQ Space Analytics", "Veltrix Sensing"]},
    )
    assert r.data["companies"] == ["Orbiq Spaces Inc", "Veltrix Sensing"]


async def test_search_results_are_not_evidence(toolbox: FixtureToolbox) -> None:
    hits = (await toolbox.call(CTX, "products.search", {"query": "veltrix"})).data["items"]
    assert hits and all("source_id" not in h for h in hits)
    snippet = hits[0]["snippet"]
    for source_id in (hits[0]["result_id"], "src_" + "0" * 12):
        r = await toolbox.call(CTX, "evidence.excerpt", {"source_id": source_id, "quote": snippet})
        assert r.outcome is ToolOutcome.FAILED
    # the same wording is accepted only once it comes from the fetched page text
    page = await toolbox.call(CTX, "pages.fetch", {"url": hits[0]["url"]})
    quote = page.data["text"].split("<p>")[1].split("</p>")[0]
    ok = await toolbox.call(
        CTX, "evidence.excerpt", {"source_id": page.data["source_id"], "quote": quote}
    )
    assert ok.outcome is ToolOutcome.OK


async def test_excerpt_must_match_source_byte_for_byte(toolbox: FixtureToolbox) -> None:
    page = await toolbox.call(CTX, "pages.fetch", {"url": NIMBLE})
    sid = page.data["source_id"]
    good = await toolbox.call(CTX, "evidence.excerpt", {"source_id": sid, "quote": "$6 per sensor"})
    bad = await toolbox.call(CTX, "evidence.excerpt", {"source_id": sid, "quote": "$7 per sensor"})
    assert good.outcome is ToolOutcome.OK and bad.outcome is ToolOutcome.FAILED


async def test_conflicting_price_pages_both_fetchable(toolbox: FixtureToolbox) -> None:
    prices = []
    for url in ("https://nimbleroom.example/product", NIMBLE):
        prices.append((await toolbox.call(CTX, "pages.fetch", {"url": url})).data["text"])
    assert prices[0] != prices[1]


async def test_patent_ids_statuses_families_and_conflicts(toolbox: FixtureToolbox) -> None:
    fam = await toolbox.call(PCTX, "patents.family", {"id": "SYN-US-1100001"})
    assert [(i["id"], i["status"]) for i in fam.data["items"]] == [
        ("SYN-US-1100001", "Application pending"),
        ("SYN-EP-1100002", "Granted"),
    ]
    doc = await toolbox.call(PCTX, "patents.fetch", {"id": "SYN-US-1100001"})
    assert "Independent claims" in doc.data["text"] and "walk test" in doc.data["text"]
    first = fam.data["items"][0]  # T09: two registers disagree, both stay visible
    assert "Abandoned" in first["status_records"]
    assert "Application pending" in first["status_records"]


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
        PCTX,
        "forms.fill",
        {"form": "disclosure_form:c1", "fields": {"title": "T", "contributors": "A, B"}},
    )
    v = await toolbox.call(PCTX, "forms.validate", {"id": d.data["form_id"]})
    assert v.data["status"]["title"] == "complete"
    assert v.data["status"]["contributors"] == "needs_counsel"
    assert v.data["status"]["problem"] == "missing"
    ws = {"form": "filing_worksheet:c1", "fields": {"inventors": "A"}}
    await toolbox.call(PCTX, "forms.fill", ws)
    p = await toolbox.call(PCTX, "packets.build", {"candidate": "c1"})
    got = await toolbox.call(PCTX, "artifacts.get", {"artifact_id": p.data["artifact_id"]})
    assert json.loads(got.data["content"])["readiness"] == "draft"  # fields missing: no override
    bad = await toolbox.call(PCTX, "forms.fill", {"form": "disclosure_form", "fields": {"x": "y"}})
    assert bad.outcome is ToolOutcome.FAILED
    unfilled = await toolbox.call(PCTX, "packets.build", {"candidate": "other"})
    assert unfilled.outcome is ToolOutcome.FAILED


async def test_timeout_fault_and_bad_input(toolbox: FixtureToolbox, faults: FaultSwitches) -> None:
    faults.timeout_tools.add("docs.read")
    assert (await toolbox.call(CTX, "docs.read", {"id": "x"})).outcome is ToolOutcome.TIMEOUT
    faults.timeout_tools.clear()
    assert (await toolbox.call(CTX, "docs.list", {"nope": 1})).outcome is ToolOutcome.FAILED
    assert (await toolbox.call(CTX, "docs.read", {"id": "missing"})).outcome is ToolOutcome.FAILED


async def test_bad_fixture_data_is_a_typed_failure_not_a_crash(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    (world_dir / "keywords" / "keywords.json").write_text(
        '{"keywords": [{"keyword_id": "K", "monthly_searches": {"kind": "weird"}}]}'
    )
    r = await toolbox.call(CTX, "keywords.query", {"query": ""})
    assert r.outcome is ToolOutcome.FAILED and r.error
    (world_dir / "keywords" / "keywords.json").write_text("not json")
    assert (await toolbox.call(CTX, "keywords.query", {"query": ""})).outcome is ToolOutcome.FAILED


WRONG_INSIDE = {  # right top-level key, wrong thing inside it
    "keywords/keywords.json": ('{"keywords": [1]}', '{"keywords": 5}'),
    "search/results.json": ('{"queries": []}', '{"queries": {"q": [3]}}'),
    "patents/publications.json": ('{"publications": 3}',),
    "patents/legal_status.json": ('{"records": [null]}',),
    "templates/disclosure_form.json": ('{"fields": "x"}',),
}


async def test_wrong_shaped_fixtures_are_typed_failures(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    cases = {
        "keywords/keywords.json": ("keywords.query", {"query": ""}, CTX),
        "reviews/reviews.json": ("reviews.query", {"query": ""}, CTX),
        "search/results.json": ("products.search", {"query": ""}, CTX),
        "patents/publications.json": ("patents.search", {"query": ""}, PCTX),
        "patents/legal_status.json": ("patents.family", {"id": "SYN-US-1100001"}, PCTX),
        "templates/disclosure_form.json": (
            "forms.fill",
            {"form": "disclosure_form", "fields": {}},
            PCTX,
        ),
    }
    for rel, (tool, args, ctx) in cases.items():
        original = (world_dir / rel).read_text()
        for broken in ("{}", "[]", *WRONG_INSIDE.get(rel, ())):
            (world_dir / rel).write_text(broken)
            r = await toolbox.call(ctx, tool, args)
            assert r.outcome is ToolOutcome.FAILED and r.error, (rel, broken)
        (world_dir / rel).write_text(original)


async def test_page_without_a_body_is_not_a_source(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    url = "https://quillonpresence.example/product"
    page = world_dir / "competitors" / "quillon_product.json"
    page.write_text(json.dumps({"url": url, "fetch": {"status": 200}}))
    assert (await toolbox.call(CTX, "pages.fetch", {"url": url})).outcome is ToolOutcome.FAILED
    for body in (None, "", "  \n", {"kind": "unverified", "reason": "x"}):
        page.write_text(json.dumps({"url": url, "fetch": {"status": 200, "body": body}}))
        got = await toolbox.call(CTX, "pages.fetch", {"url": url})
        assert got.outcome is ToolOutcome.FAILED and got.data == {}, body
    page.write_text(json.dumps({"url": url, "fetch": {"status": None, "body": "x"}}))
    assert (await toolbox.call(CTX, "pages.fetch", {"url": url})).outcome is ToolOutcome.FAILED


async def test_typed_value_without_a_reason_is_refused(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    (world_dir / "keywords" / "keywords.json").write_text(
        '{"keywords": [{"keyword_id": "K", "v": {"kind": "unknown"}}]}'
    )
    assert (await toolbox.call(CTX, "keywords.query", {"query": ""})).outcome is ToolOutcome.FAILED


async def test_row_search_finds_text_inside_typed_cells(toolbox: FixtureToolbox) -> None:
    by_value = await toolbox.call(CTX, "keywords.query", {"query": "1900"})
    assert [r["keyword_id"] for r in by_value.data["items"]] == ["K-01"]
    by_reason = await toolbox.call(CTX, "keywords.query", {"query": "not reported"})
    assert [r["keyword_id"] for r in by_reason.data["items"]] == ["K-06"]


async def test_html_page_missing_or_empty_is_a_typed_failure(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    url = "https://veltrixsensing.example/product"
    page = world_dir / "competitors" / "veltrix_product.html"
    page.write_text("")
    got = await toolbox.call(CTX, "pages.fetch", {"url": url})
    assert got.outcome is ToolOutcome.FAILED and got.data == {}
    page.unlink()
    got = await toolbox.call(CTX, "pages.fetch", {"url": url})
    assert got.outcome is ToolOutcome.FAILED and got.data == {}


async def test_a_note_json_in_competitors_does_not_break_other_pages(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    (world_dir / "competitors" / "extra.json").write_text('{"label": "notes only"}')
    got = await toolbox.call(CTX, "pages.fetch", {"url": "https://veltrixsensing.example/product"})
    assert got.outcome is ToolOutcome.OK


async def test_input_errors_and_fixture_errors_are_told_apart(
    world_dir: Path, toolbox: FixtureToolbox
) -> None:
    bad_arg = await toolbox.call(CTX, "docs.list", {"nope": 1})
    assert bad_arg.error and bad_arg.error.startswith("bad input")
    (world_dir / "keywords" / "keywords.json").write_text('{"keywords": 5}')
    bad_fixture = await toolbox.call(CTX, "keywords.query", {"query": ""})
    assert bad_fixture.error and bad_fixture.error.startswith("bad fixture data")
