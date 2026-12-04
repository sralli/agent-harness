"""REF30: a typed finding's value is the stated item, found in its excerpt, never the whole page.

The live run on 2026-12-04 saved a price finding whose value was the product page's HTML; the
contract passed it. `value_in_excerpt` now fails it with a line the model can act on.
"""

from __future__ import annotations

from tests.unit.ref27.story import Story
from tests.unit.ref27.support import Json, checked

RULE = "contract.rule.value_in_excerpt"


def first_quoted(body: Json) -> Json:
    return next(f for f in body["findings"] if f["kind"] in ("fact", "vendor_claim"))


async def test_the_reference_findings_pass(story: Story) -> None:
    out = await checked(story, "type-findings", lambda _b: None)
    assert not [f for f in out if f.check == RULE]


async def test_a_page_as_the_value_fails(story: Story) -> None:
    def page(body: Json) -> None:
        f = first_quoted(body)
        f["value"] = f"<html><body><p>{f['excerpt']}</p></body></html>"

    out = await checked(story, "type-findings", page)
    text = " ".join(f.detail for f in out if f.check == RULE)
    assert "page text" in text and "findings[" in text


async def test_a_value_the_excerpt_does_not_say_fails(story: Story) -> None:
    def guessed(body: Json) -> None:
        first_quoted(body)["value"] = "$99 per sensor per month"

    out = await checked(story, "type-findings", guessed)
    assert any("is not in its excerpt" in f.detail for f in out if f.check == RULE)
