"""Verify a quote against its source text, then save it as an excerpt."""

import json

from harness_sdk import evidence, finish
from harness_sdk.client import ToolError


def quote_in_source(source_text: str, quote: str) -> bool:
    return bool(quote) and quote in source_text


def cite(source_id: str, source_text: str, quote: str) -> dict[str, str]:
    """Save the quote exactly as given; the door requires it byte for byte in the source."""
    if not quote_in_source(source_text, quote):
        return {"status": "unverified", "reason": "quote not found verbatim in source text"}
    try:
        saved = evidence.excerpt(source_id=source_id, quote=quote)
    except ToolError as exc:
        return {"status": "unverified", "reason": f"excerpt not saved: {exc}"}
    return {"status": "ok", "excerpt_id": saved["excerpt_id"]}


def result_text(result: dict[str, str]) -> str:
    return json.dumps(result, sort_keys=True)


def run(source_id: str, source_text: str, quote: str) -> None:
    finish(result_text(cite(source_id, source_text, quote)))
