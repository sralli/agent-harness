"""REF24: the report answers the person's request in plain words, then gives the counts last."""

from __future__ import annotations

import pytest
from tests.support import ALICE
from tests.unit.ref18.test_welcome_and_report import (
    FixedModel,
    patent_chat,
    refs_of,
    report,
    reporter,
    research_chat,
)
from tests.unit.test_chat_endpoint import Chat

from harness.api.report_models import RunReportBody
from harness.domain.plain_answer import answer

REQUEST = "Research who already solves room occupancy sensing and what customers say is missing."


async def fake_overview(agent: str, chat: Chat, request: str) -> tuple[str, RunReportBody]:
    """The overview the app's own fake model writes for the chat's saved work."""
    model = chat.stack.graph._reports._model  # pyright: ignore[reportPrivateUsage,reportAttributeAccessIssue]
    signals = await reporter(chat, model).signals(  # pyright: ignore[reportArgumentType]
        ALICE, "t-a", "r-a", agent, "done", await refs_of(chat), request
    )
    body = RunReportBody.model_validate(next(s for s in signals if s.name == "report.ready").value)
    return body.overview, body


@pytest.mark.asyncio
async def test_the_research_answer_covers_sellers_complaints_and_the_test_then_the_counts() -> None:
    chat = await research_chat()
    text, body = await fake_overview("research", chat, REQUEST)
    assert not text.startswith("The research run recorded")
    assert text.startswith("Companies already selling it, with the price their pages state:")
    assert "$5 per sensor per month" in text  # a price from a page, with its marker
    assert "Customers complain about" in text and "unique reviews" in text
    assert "small sample" in text and "nothing measured yet" in text
    assert text.index("The proposed test:") < text.index("In all,")  # the counts are the last line
    assert text.rstrip().endswith("unknowns.") or "findings:" in text.split("In all,")[1]
    assert body.citations  # each sentence points at its findings


@pytest.mark.asyncio
async def test_the_fallback_text_is_the_same_plain_answer() -> None:
    chat = await research_chat()
    body, _ = await report(chat, FixedModel(None), "research")
    assert body.overview.startswith("Companies already selling it")
    assert "In all," in body.overview


@pytest.mark.asyncio
async def test_the_report_call_is_given_the_request_and_the_proposed_test() -> None:
    chat = await research_chat()
    model = FixedModel(None)
    await reporter(chat, model).signals(
        ALICE, "t-a", "r-b", "research", "done", await refs_of(chat), REQUEST
    )
    facts = model.seen[0]
    assert facts["request"] == REQUEST
    assert str(facts["proposed_test"]).startswith("Ask 10 facility managers")


@pytest.mark.asyncio
async def test_the_patent_answer_leads_with_the_recommendation_per_invention() -> None:
    chat = await patent_chat()
    text, _ = await fake_overview("patent", chat, "Review our patent disclosures")
    assert text.startswith("Suggested next step for each invention: INV-")
    assert text.rstrip().split("In all,")[-1].strip().endswith(".")
    assert not text.startswith("The patent run")


def test_no_findings_say_so_plainly() -> None:
    assert answer("research", "done", []) == "The research run finished. It recorded no findings."
