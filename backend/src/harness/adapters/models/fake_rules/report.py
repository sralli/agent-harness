"""report: the overview, follow-ups and document paragraphs of a run, read from the findings.

Facts: `agent`, `status`, `request`, `findings` (each `{id, kind, text, sources}`),
`proposed_test` and `suggested_follow_ups` (`{label, prompt}`). The overview is the plain
answer written from the findings (`domain.plain_answer`); the follow-ups are the suggestions as
given. No finding is added or changed.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from harness.adapters.models.fake_rules.facts import rows
from harness.domain.context import StepContext
from harness.domain.plain_answer import answer
from harness.domain.results import ModelInputs


def report_rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
    facts = inputs.facts
    found = rows(facts.get("findings"))
    counts = Counter(str(f.get("kind", "")).replace("_", " ") for f in found)
    test = facts.get("proposed_test")
    overview = answer(
        str(facts.get("agent", "The")),
        str(facts.get("status", "done")),
        found,
        test if isinstance(test, str) else None,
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
