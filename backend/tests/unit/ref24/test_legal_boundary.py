"""REF24: the legal-boundary check runs over what the report and the documents show."""

from __future__ import annotations

import pytest
from tests.support import ALICE
from tests.unit.ref18.test_welcome_and_report import (
    FixedModel,
    refs_of,
    reporter,
    research_chat,
)

from harness.api.legal_boundary import LEFT_OUT, LegalBoundary
from harness.api.report_models import RunReportBody
from harness.api.wiring import BACKEND
from harness.domain.decisions import ReportOut

BOUNDARY = LegalBoundary(BACKEND / "skills")


def test_a_sentence_with_a_legal_view_is_replaced_and_the_rest_stays() -> None:
    text = "INV-1 ranks first. The sensor is patentable in the US. Ask counsel next."
    cleaned = BOUNDARY.clean(text)
    assert cleaned == f"INV-1 ranks first. {LEFT_OUT} Ask counsel next."


def test_ordinary_words_pass_untouched() -> None:
    text = "Veltrix makes a vendor claim. Only the independent claims were reviewed."
    assert BOUNDARY.clean(text) == text


def test_markdown_checks_text_lines_and_leaves_quotes_and_table_rows() -> None:
    markdown = "\n".join(
        [
            "# Memo",
            "We have freedom to operate here.",
            "> This memo says nothing about freedom to operate.",
            "| INV-1 | the filing deadline is soon |",
            "- A fine list item.",
        ]
    )
    lines = BOUNDARY.clean_markdown(markdown).split("\n")
    assert lines[1] == LEFT_OUT
    assert lines[2] == "> This memo says nothing about freedom to operate."
    assert lines[3] == "| INV-1 | the filing deadline is soon |"
    assert lines[4] == "- A fine list item."


@pytest.mark.asyncio
async def test_a_report_with_a_legal_view_from_the_model_is_cleaned_before_it_shows() -> None:
    chat = await research_chat()
    # only a patent report is held to the word list, so the skill's check is what stops this one
    answer = ReportOut(
        overview="Veltrix is first on price. The design would infringe the cited family.",
        summary="The design would infringe the family. It is a price ranking.",
    )
    signals = await reporter(chat, FixedModel(answer)).signals(
        ALICE, "t-x", "r-x", "research", "done", await refs_of(chat)
    )
    body = RunReportBody.model_validate(next(s for s in signals if s.name == "report.ready").value)
    assert "infringe" not in body.overview and LEFT_OUT in body.overview
