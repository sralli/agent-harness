"""summarize: text templates that read the facts they are given.

Facts: `template` and its inputs. `context_summary` (tool mode folding its own history) lists one
line per call in `history[summarize.from : summarize.through]`, after any `summary_so_far`: the
tool, a one-line argument summary and the outcome, never the data. `competitor_table` reads
`pages` (a list of `{"company": str, "source_id": str, "text": str}`) and takes the price from the
page text (`$N per ...`); a page without one shows `Unknown`. Any other template lists `lines`.
"""

from __future__ import annotations

import re
from typing import Any

from harness.adapters.models.fake_rules.facts import Row, rows, strings
from harness.adapters.models.fake_rules.facts import row as one_row
from harness.domain.context import StepContext
from harness.domain.labels import args_summary
from harness.domain.results import ModelInputs

_PRICE = re.compile(
    r"\$\s?\d[\d,]*(?:\.\d+)?(?:\s*(?:per|/)\s*[a-z ]+?(?=[.,;<]|$))?", re.IGNORECASE
)


def price_in(text: str) -> str:
    found = _PRICE.search(text)
    return found.group(0).strip() if found else "Unknown"


def _competitor_table(pages: list[Row]) -> str:
    lines = ["| Company | Price | Source |", "|---|---|---|"]
    for row in sorted(pages, key=lambda r: str(r.get("company", ""))):
        lines.append(
            f"| {row.get('company', 'Unknown')} | {price_in(str(row.get('text', '')))} "
            f"| {row.get('source_id', 'Unknown')} |"
        )
    return "\n".join(lines)


def _context_summary(facts: dict[str, Any]) -> str:  # Any: JSON facts
    span = one_row(facts.get("summarize"))
    history = rows(facts.get("history"))[int(span.get("from", 0)) : int(span.get("through", 0))]
    lines = [str(facts["summary_so_far"])] if facts.get("summary_so_far") else []
    for call in history:
        shown = args_summary(one_row(call.get("args")))
        lines.append(f"{call.get('tool')}({shown}): {call.get('outcome')}")
    return "\n".join(lines)


def summarize_rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
    facts = inputs.facts
    if facts.get("template") == "context_summary":
        return {"text": _context_summary(facts)}
    if facts.get("template") == "competitor_table":
        return {"text": _competitor_table(rows(facts.get("pages")))}
    lines = [f"- {line}" for line in strings(facts.get("lines"))]
    return {"text": "\n".join(lines) if lines else "Nothing to summarize."}
