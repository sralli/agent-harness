"""route: keyword rules over the user's message.

Facts: `message` (str), and `conversation` (earlier {role, text} turns) when there is one.
Patent words go to the patent agent, market and competitor words to research. An agent
added by a plug-in folder is chosen when the message names it. A message
with none of these gets one clarifying question (`agent` is `clarify`, `reason`
holds the question), as the router expects.
"""

from __future__ import annotations

from typing import Any

from harness.adapters.models.fake_rules.facts import rows
from harness.domain.context import StepContext
from harness.domain.results import ModelInputs

_PATENT_WORDS = ("patent", "invention", "disclosure", "prior art", "counsel")
_RESEARCH_WORDS = (
    "research",
    "competitor",
    "customer",
    "market",
    "vendor",
    "alternative",
    "solution",
    "complain",
    "review",
    "pricing",
    "product",
    "sells",
    "who already",
    "who offers",
)
CLARIFYING_QUESTION = (
    "Do you want market and competitor research, or a review of patent disclosures for counsel?"
)


_BUILT_IN = ("research", "patent")


def _agent_names(inputs: ModelInputs) -> list[str]:
    return [str(a.get("name", "")) for a in rows(inputs.facts.get("agents"))]


def _earlier_user_text(inputs: ModelInputs) -> str:
    """What the person said before, for a short reply to a clarifying question ("yes, that")."""
    turns = rows(inputs.facts.get("conversation"))
    return " ".join(str(t.get("text", "")) for t in turns if t.get("role") == "user").lower()


def route_rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
    text = str(inputs.facts.get("message", "")).lower()
    answer = _route_text(inputs, text)
    if answer["agent"] == "clarify" and inputs.facts.get("conversation"):
        earlier = _route_text(inputs, _earlier_user_text(inputs))
        if earlier["agent"] != "clarify":
            return {**earlier, "reason": f"earlier in the conversation: {earlier['reason']}"}
    return answer


def _route_text(inputs: ModelInputs, text: str) -> dict[str, Any]:  # Any: JSON answer
    named = [n for n in _agent_names(inputs) if n not in _BUILT_IN and n in text.split()]
    if named:
        return {"agent": named[0], "reason": f"message names the {named[0]} agent"}
    hits = [w for w in _PATENT_WORDS if w in text]
    if hits:
        return {"agent": "patent", "reason": f"message mentions {', '.join(hits)}"}
    found = [w for w in _RESEARCH_WORDS if w in text]
    if found:
        return {"agent": "research", "reason": f"message mentions {', '.join(found)}"}
    return {"agent": "clarify", "reason": CLARIFYING_QUESTION}
