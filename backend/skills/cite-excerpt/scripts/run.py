"""Verify a quote against its source text, then save it as an excerpt."""

import json

from harness_sdk import evidence, finish


def _norm(text: str) -> str:
    return " ".join(text.split())


def quote_in_source(source_text: str, quote: str) -> bool:
    q = _norm(quote)
    return bool(q) and q in _norm(source_text)


def cite(source_id: str, source_text: str, quote: str) -> dict[str, str]:
    if not quote_in_source(source_text, quote):
        return {"status": "unverified", "reason": "quote not found verbatim in source text"}
    saved = evidence.excerpt(source_id=source_id, quote=_norm(quote))
    return {"status": "ok", "excerpt_id": saved["excerpt_id"]}


def result_text(result: dict[str, str]) -> str:
    return json.dumps(result, sort_keys=True)


def run(source_id: str, source_text: str, quote: str) -> None:
    finish(result_text(cite(source_id, source_text, quote)))
