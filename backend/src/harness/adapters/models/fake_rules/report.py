"""report: the overview, follow-ups and document paragraphs of a run, read from the findings.

Facts: `agent`, `status`, `findings` (each `{id, kind, text, sources}`) and
`suggested_follow_ups` (`{label, prompt}`). The overview counts the findings by kind; the
follow-ups are the suggestions as given. No finding is added or changed.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from harness.adapters.models.fake_rules.facts import rows
from harness.domain.context import StepContext
from harness.domain.results import ModelInputs

_LEAD = 170  # longest finding quoted whole in the overview; a longer one is left out, never cut
_ORDER = ("conflict", "fact", "vendor_claim", "inference")


def _lead(found: list[dict[str, Any]]) -> str:  # Any: JSON rows
    """Up to three findings, most telling first, each quoted briefly with its [id] marker."""
    out, taken = "", 0
    for kind in _ORDER:
        for f in found:
            text = str(f.get("text", "")).strip().rstrip(".")
            if f.get("kind") == kind and len(text) <= _LEAD and taken < 3:
                out += f"{text} [{f.get('id', '')}]. "
                taken += 1
                break
    return out


def report_rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
    facts = inputs.facts
    found = rows(facts.get("findings"))
    counts = Counter(str(f.get("kind", "")).replace("_", " ") for f in found)
    parts = ", ".join(f"{n} {kind}{'s' if n != 1 else ''}" for kind, n in counts.items())
    agent = str(facts.get("agent", "The"))
    overview = (
        f"The {agent} run recorded {len(found)} findings from saved evidence: {parts}. "
        f"{_lead(found)}".strip()
        if found
        else f"The {agent} run recorded no findings."
    )
    follow_ups: list[dict[str, Any]] = [  # Any: JSON answer
        {"label": s.get("label", ""), "prompt": s.get("prompt", ""), "mentions": []}
        for s in rows(facts.get("suggested_follow_ups"))
    ]
    open_items = counts["conflict"] + counts["unknown"]
    meaning = (
        f"{open_items} of the {len(found)} findings are conflicts or unknowns, so those are the "
        "places to look first before relying on the rest."
        if found and open_items
        else ""
    )
    return {
        "overview": overview,
        "mentions": [],
        "follow_ups": follow_ups,
        "summary": overview,
        "meaning": meaning,
    }
