"""REF20: model markup never reaches the page, the code owns the citation markers, a run that did
not finish says so above its answer, and the stats name distinct calls."""

from __future__ import annotations

import pytest
from tests.support import ALICE
from tests.unit.test_chat_endpoint import Chat

from harness.api.agui.seams import CustomSignal, TextReply, TextStream
from harness.api.report_models import ReportFinding, ReportSource
from harness.api.report_text import numbered, plain
from harness.api.run_report import validated
from harness.core.loop import LoopResult
from harness.domain.decisions import ReportOut

SOURCE = ReportSource(id="src_aa", label="Vendor page", excerpt="Price: $5")
FINDINGS = [ReportFinding(id="F1", text="Price is $5", kind="fact", sources=[SOURCE])]


def test_images_links_urls_and_tags_are_stripped_from_the_models_overview() -> None:
    out = ReportOut(
        overview=(
            "Price is $5 [F1] ![tracker](https://evil.example/p.png?x=1) and "
            "[the vendor](https://evil.example/go) see https://evil.example/raw "
            "or www.evil.example "
            "<script>alert(1)</script><b>bold</b>."
        ),
        mentions=["F1"],
    )
    shown, _ = validated(out, FINDINGS, "research")
    assert shown is not None
    for bad in ("![", "](", "http", "www.", "<", "evil"):
        assert bad not in shown, bad
    assert "the vendor" in shown and "[F1]" in shown  # the words stay, so the answer still reads


def test_plain_leaves_ordinary_text_alone() -> None:
    assert (
        plain("Two vendors differ on price [F1]. Cost: $5 < $9.")
        == "Two vendors differ on price [F1]. Cost: $5 < $9."
    )


def test_a_number_the_model_typed_is_not_a_citation() -> None:
    text, cites = numbered("Prices differ [F1] and sources agree [7] and [1].", FINDINGS)
    assert text == "Prices differ [1] and sources agree and." and [c.n for c in cites] == [1]


@pytest.mark.asyncio
async def test_a_run_that_did_not_finish_says_so_above_its_answer() -> None:
    chat = Chat()
    graph = chat.stack.graph
    real = await graph._loop.start(  # pyright: ignore[reportPrivateUsage]
        ALICE, "t-part", "run-part", "Research who already solves room occupancy sensing."
    )
    partial = LoopResult(
        status="partial", reason="Ran out of calls. More detail.", agent="research", refs=real.refs
    )
    signals = [s async for s in graph._after_loop(ALICE, "t-part", "run-part", partial)]  # pyright: ignore[reportPrivateUsage]
    said = [i for i, s in enumerate(signals) if isinstance(s, TextReply)]
    assert len(said) == 1
    line = signals[said[0]]
    assert isinstance(line, TextReply)
    assert line.text == "Research stopped with a partial result (Ran out of calls. More detail.)."
    names = [s.name if isinstance(s, CustomSignal) else None for s in signals]
    assert said[0] < names.index("report.ready") and isinstance(signals[-1], TextStream)
    done = [s async for s in graph._after_loop(ALICE, "t-part", "run-part", real)]  # pyright: ignore[reportPrivateUsage]
    assert not any(isinstance(s, TextReply) for s in done)  # a finished run needs no extra line


@pytest.mark.asyncio
async def test_the_stats_count_distinct_calls() -> None:
    chat = Chat()
    events = await chat.say("t-stats", "Research who already solves room occupancy sensing.")
    stats = next(e for e in events if e.get("name") == "report.ready")["value"]["stats"]
    calls = await chat.stack.tool_calls.list_for_run(ALICE, events[0]["runId"])
    assert stats["tool_calls"] == len(calls)
    assert stats["distinct_tool_calls"] == len({(c.tool, c.args_hash) for c in calls})
    assert stats["distinct_tool_calls"] <= stats["tool_calls"]


@pytest.mark.asyncio
async def test_a_conflict_carries_both_sources_with_their_excerpts() -> None:
    chat = Chat()
    graph = chat.stack.graph
    real = await graph._loop.start(  # pyright: ignore[reportPrivateUsage]
        ALICE, "t-conf", "run-conf", "Research who already solves room occupancy sensing."
    )
    signals = [s async for s in graph._after_loop(ALICE, "t-conf", "run-conf", real)]  # pyright: ignore[reportPrivateUsage]
    ready = next(s for s in signals if isinstance(s, CustomSignal) and s.name == "report.ready")
    conflict = next(f for f in ready.value["findings"] if f["kind"] == "conflict")  # pyright: ignore[reportIndexIssue,reportCallIssue,reportGeneralTypeIssues]
    excerpts = [s["excerpt"] for s in conflict["sources"]]
    assert len(excerpts) == 2 and len({s["id"] for s in conflict["sources"]}) == 2
    assert any("$4" in e for e in excerpts)
    assert any("$6" in e and "minimum 20" in e for e in excerpts)
    labels = [s["label"] for s in conflict["sources"]]
    assert len(set(labels)) == 2  # each side is named by its own value
