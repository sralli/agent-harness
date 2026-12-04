"""REF28: a run whose searches all came back empty, or whose code hides a failed tool call, is not
a finished step; and a run's status says how it ended."""

from __future__ import annotations

import json
from typing import Any

from tests.support import ALICE
from tests.unit.ref26.test_agentic_code import Spy, Writer, _job  # pyright: ignore[reportPrivateUsage]
from tests.unit.ref27.story import Story
from tests.unit.ref27.support import Json, checked

from harness.core.loop.code_writer import StepCodeWriter
from harness.core.loop.run_checks import search_failures, swallowed_errors
from harness.core.loop.sdk_reference import sdk_reference
from harness.domain.loop import AgentManifest
from harness.domain.results import CodeRunResult, Limits, SdkCall, ToolResult
from harness.domain.types import CodeRunStatus, RunStatus, ToolOutcome


def search(tool: str, query: str, items: list[dict[str, str]]) -> SdkCall:
    result = ToolResult(tool=tool, outcome=ToolOutcome.OK, call_key="k", data={"items": items})
    return SdkCall(position=0, tool=tool, args={"query": query}, result=result)


def run_of(*calls: SdkCall) -> CodeRunResult:
    return CodeRunResult(code_hash="h", status=CodeRunStatus.OK, calls=list(calls))


# (a) the contracts ask for content where the brief requires it


async def test_an_empty_output_fails_the_contract_where_content_is_required(story: Story) -> None:
    cases: list[tuple[str, str, Any]] = [
        ("find-competitors", "must list at least one item", lambda b: b.clear()),
        ("resolve-companies", "companies", lambda b: b.update(companies=[])),
        ("build-competitor-matrix", "rows", lambda b: b.update(rows=[])),
        ("type-findings", "findings", lambda b: b.update(findings=[])),
        ("voice-of-customer", "reviews_read", lambda b: b.update(review_findings=[])),
    ]
    for skill, says, empty in cases:
        out = await checked(story, skill, empty)
        text = " ".join(f.detail for f in out)
        assert says in text and any(f.check.startswith("contract.rule") for f in out), skill


async def test_a_voice_step_that_read_nothing_may_list_nothing(story: Story) -> None:
    def nothing_read(body: Json) -> None:
        body.update(review_findings=[], reviews_read=0)

    out = await checked(story, "voice-of-customer", nothing_read)
    assert not [f for f in out if f.check == "contract.rule.min_items_if_read"]


# (b) every search came back empty


def test_all_searches_empty_fails_with_the_queries_named() -> None:
    out = search_failures(
        run_of(
            search("products.search", "radar occupancy sensing", []),
            search("products.search", "room presence detector", []),
        )
    )
    (one,) = out
    assert one.check == "run.empty_searches"
    assert "all 2 searches returned no results" in one.detail
    assert "'radar occupancy sensing', 'room presence detector'" in one.detail
    assert "use fewer and more general words" in one.detail


def test_one_search_with_results_is_enough() -> None:
    hit = search("products.search", "radar", [{"id": "r1"}])
    assert search_failures(run_of(search("products.search", "a b c", []), hit)) == []
    assert search_failures(run_of()) == []  # no search at all is not an empty search


async def test_the_verdict_sends_an_all_empty_run_back() -> None:
    manifest = AgentManifest(
        name="a", purpose="p", instructions="i", phases=[], tools=[], skills=[], limits=Limits()
    )
    writer = StepCodeWriter(Writer(["x"]), Spy([]), manifest)
    got = await writer.verdict(
        _job("Searches.", [], []), run_of(search("patents.search", "x y", [])), 1
    )
    assert [f.check for f in got] == ["run.empty_searches"]


# (c) the reference tells the model how search matches


def test_the_sdk_reference_says_search_matches_every_word() -> None:
    text = sdk_reference(("products.search", "patents.search", "docs.list"))
    assert text.count("every word of the query; use 1 to 3 general words and widen if empty") == 3


# (d) no silent error swallowing around a tool call

SWALLOWED = """
from harness_sdk import products
leads = []
for q in ["a b", "c d"]:
    try:
        leads += products.search(query=q)["items"]
    except Exception:
        continue
"""


def test_a_broad_except_that_only_continues_around_a_tool_call_is_fed_back() -> None:
    (one,) = swallowed_errors(SWALLOWED)
    assert one.check == "run.swallowed_error"
    assert "do not swallow tool errors" in one.detail and "unverified" in one.detail
    assert swallowed_errors(SWALLOWED.replace("Exception", "BaseException"))
    assert swallowed_errors(SWALLOWED.replace("except Exception", "except"))
    assert swallowed_errors(SWALLOWED.replace("continue", "pass"))


def test_a_handler_that_reports_or_a_try_without_a_tool_call_is_fine() -> None:
    reported = SWALLOWED.replace("continue", "failed.append(q)")
    assert swallowed_errors(reported) == []
    no_tool = "try:\n    x = int('1')\nexcept Exception:\n    pass\n"
    assert swallowed_errors(no_tool) == []
    narrow = SWALLOWED.replace("Exception", "ToolError")
    assert swallowed_errors(narrow) == []


async def test_the_first_attempt_is_sent_back_once_for_it(tmp_path: Any) -> None:
    from tests.unit.ref26.test_agentic_code import SAVER, _rig  # pyright: ignore[reportPrivateUsage]

    swallowing = (
        SWALLOWED
        + "\nfrom harness_sdk import artifacts, finish\nartifacts.save('k', 'c')\nfinish('ok')\n"
    )
    model = Writer([swallowing, SAVER])
    rig = _rig(tmp_path, model)
    assert (await rig.loop.start(ALICE, "t1", "run1", "go")).status == "done"
    assert len(model.writes) == 2
    checks = model.writes[1].facts["history"][0]["failed_checks"]
    assert [c["check"] for c in checks] == ["run.swallowed_error"]
    json.dumps(checks)


# (e) the run's status is how it ended


async def test_a_blocked_run_is_recorded_as_blocked_not_done() -> None:
    from tests.unit.test_chat_endpoint import Chat, interrupt_of

    chat = Chat()
    interrupt_of(await chat.say("t-b", "Review our patent disclosures: which deserve counsel?"))
    runs = await chat.stack.runs.list_for_user(ALICE)
    assert [r.status for r in runs if r.thread_id == "t-b"] == [RunStatus.BLOCKED]
