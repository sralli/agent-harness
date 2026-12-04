"""The welcome card: what each registered agent can do, read from the manifests.

A plug-in agent folder shows up here with no code change; its `can` and `examples` lists in
agent.yaml are the whole input. The same value is the `capabilities` AG-UI event and the body of
GET /agents.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from harness.domain.labels import humanize
from harness.ports import AgentRegistry

NOTE = (
    "Ask in plain words. Everything runs on fictional sample data, and nothing is sent to "
    "anyone until you approve it."
)


class AgentCapability(BaseModel):
    name: str
    title: str
    purpose: str
    can: list[str]
    examples: list[str]


class CapabilitiesCard(BaseModel):
    agents: list[AgentCapability]
    note: str


class Capabilities:
    def __init__(self, agents: AgentRegistry) -> None:
        self._agents = agents

    def card(self) -> CapabilitiesCard:
        manifests = [self._agents.get(name) for name in self._agents.names()]
        return CapabilitiesCard(
            agents=[
                AgentCapability(
                    name=m.name,
                    title=humanize(m.name),
                    purpose=m.purpose,
                    can=m.can,
                    examples=m.examples,
                )
                for m in manifests
            ],
            note=NOTE,
        )

    def value(self) -> dict[str, Any]:  # Any: event JSON
        return self.card().model_dump(mode="json")
