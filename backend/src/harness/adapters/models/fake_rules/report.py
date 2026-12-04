"""report: the overview and follow-ups of a finished run, read from the findings given.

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


def report_rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
    facts = inputs.facts
    found = rows(facts.get("findings"))
    counts = Counter(str(f.get("kind", "")).replace("_", " ") for f in found)
    parts = ", ".join(f"{n} {kind}{'s' if n != 1 else ''}" for kind, n in counts.items())
    agent = str(facts.get("agent", "The"))
    overview = (
        f"The {agent} run recorded {len(found)} findings from saved evidence: {parts}. "
        "Each finding lists the excerpts it rests on, and a finding with none is marked unverified."
        if found
        else f"The {agent} run recorded no findings."
    )
    follow_ups: list[dict[str, Any]] = [  # Any: JSON answer
        {"label": s.get("label", ""), "prompt": s.get("prompt", ""), "mentions": []}
        for s in rows(facts.get("suggested_follow_ups"))
    ]
    return {"overview": overview, "mentions": [], "follow_ups": follow_ups}
