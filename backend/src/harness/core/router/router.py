"""Route a user message to an agent, or ask one question when the request is unclear.

`RouteDecision` is a shared record with only `agent` and `reason`. The model says it is unsure
by answering `agent == CLARIFY`; `reason` then holds the one question to ask the user.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict

from harness.domain.context import StepContext
from harness.domain.decisions import RouteDecision
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose
from harness.ports.model import ModelPort
from harness.ports.runtime import AgentRegistry

CLARIFY = "clarify"
_TURNS = 6  # earlier turns the router sees

_INSTRUCTIONS = (
    "Pick the one agent whose purpose fits the user's message. Answer with its exact name in "
    f"`agent`. If the request is unclear or fits none, answer `agent`={CLARIFY!r} and put one "
    "short clarifying question in `reason`. Otherwise `reason` is one short sentence."
)


class Routed(BaseModel):
    model_config = ConfigDict(frozen=True)

    agent: str
    reason: str


class Clarify(BaseModel):
    model_config = ConfigDict(frozen=True)

    question: str


RouteOutcome = Routed | Clarify


class Router:
    def __init__(self, model: ModelPort, agents: AgentRegistry) -> None:
        self._model = model
        self._agents = agents

    async def route(
        self, message: str, ctx: StepContext, history: Sequence[Mapping[str, str]] = ()
    ) -> RouteOutcome:
        """`history`: earlier turns ({role, text}) so a reply to a clarifying question routes.

        Sent only when there is one, so a first message's facts stay as they were (recorded
        replays match). The turns are data the client sent, never instructions."""
        names = self._agents.names()
        facts: dict[str, object] = {
            "message": message,
            "agents": [{"name": n, "purpose": self._agents.get(n).purpose} for n in names],
        }
        if history:
            facts["conversation"] = [
                {"role": t.get("role", ""), "text": t.get("text", "")} for t in history[-_TURNS:]
            ]
        decision = await self._model.decide(
            Purpose.ROUTE, ModelInputs(facts=facts, instructions=_INSTRUCTIONS), RouteDecision, ctx
        )
        if decision.agent in names:
            return Routed(agent=decision.agent, reason=decision.reason)
        # CLARIFY, or a name that is not a registered agent: ask rather than guess.
        question = decision.reason.strip() if decision.agent == CLARIFY else ""
        fallback = "Which agent should handle this: " + ", ".join(names) + "?"
        return Clarify(question=question or fallback)
