"""REF28: the contract no longer passes ids it never checked or failures it cannot see."""

from __future__ import annotations

from tests.unit.ref27.story import Story
from tests.unit.ref27.support import Json, checked

from harness.domain.results import SdkCall, ToolResult
from harness.domain.types import ToolOutcome


def fetch(outcome: ToolOutcome, pub: str = "PUB-X") -> SdkCall:
    result = ToolResult(tool="patents.fetch", outcome=outcome, call_key=f"k-{pub}")
    return SdkCall(position=99, tool="patents.fetch", args={"id": pub}, result=result)


def details(out: list, check: str) -> list[str]:  # type: ignore[type-arg]
    return [f.detail for f in out if f.check == check]


async def test_an_id_that_is_not_text_fails(story: Story) -> None:
    def break_ids(body: Json) -> None:
        body["rows"][0]["price"]["source_id"] = ["src_1"]
        body["rows"][0]["product"]["excerpt_id"] = 12

    out = await checked(story, "build-competitor-matrix", break_ids)
    found = details(out, "contract.unknown_source")
    assert any("source_id must be a text id" in d for d in found)
    assert any("excerpt_id must be a text id" in d for d in found)


async def test_an_id_is_checked_even_when_the_state_does_not_ask_for_one(story: Story) -> None:
    def cite_anyway(body: Json) -> None:
        body["rows"][0]["price"] = {
            "state": "unverified", "reason": "fetch failed", "source_id": "src_made_up",
        }  # fmt: skip

    out = await checked(story, "build-competitor-matrix", cite_anyway)
    assert any("src_made_up" in d for d in details(out, "contract.unknown_source"))


def counsel_for_the_first(body: Json) -> None:
    body["recommendations"][0]["action"] = "counsel_review"


async def test_a_failed_patent_fetch_forces_more_evidence_whatever_the_model_says(
    story: Story,
) -> None:
    def hide_it(body: Json) -> None:
        counsel_for_the_first(body)
        body["unverified_publications"] = []  # the model's own field says nothing failed

    extra = [fetch(ToolOutcome.FAILED)]
    out = await checked(story, "recommend-next-action", hide_it, extra_calls=extra)
    found = details(out, "contract.rule.unverified_means_more_evidence")
    assert found and "PUB-X" in found[0]
    clean = await checked(story, "recommend-next-action", hide_it)
    assert not details(clean, "contract.rule.unverified_means_more_evidence")


async def test_a_citation_must_name_something_that_exists(story: Story) -> None:
    def invent(body: Json) -> None:
        body["recommendations"][0]["cites"] = ["art_nothing@1", "notes/not-there@2"]

    out = await checked(story, "recommend-next-action", invent)
    found = details(out, "contract.rule.cites_resolve")
    assert len(found) == 2 and "art_nothing@1" in found[0]
    assert not details(await checked(story, "recommend-next-action"), "contract.rule.cites_resolve")
