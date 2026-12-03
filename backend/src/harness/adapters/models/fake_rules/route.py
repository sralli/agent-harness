"""route: keyword rules over the user's message.

Facts: `message` (str). Patent words go to the patent agent, anything else to research.
"""

from __future__ import annotations

from typing import Any

from harness.domain.context import StepContext
from harness.domain.results import ModelInputs

_PATENT_WORDS = ("patent", "invention", "disclosure", "prior art", "counsel")


def route_rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
    text = str(inputs.facts.get("message", "")).lower()
    hits = [w for w in _PATENT_WORDS if w in text]
    if hits:
        return {"agent": "patent", "reason": f"message mentions {', '.join(hits)}"}
    return {"agent": "research", "reason": "no patent words; research is the default"}
