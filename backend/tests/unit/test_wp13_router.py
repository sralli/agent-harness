"""WP13 acceptance tests: router and routing eval."""

import json
import socket
from pathlib import Path

import pytest
from evals.routing.run import format_report, load_labels, load_prompts, run_eval
from pydantic import BaseModel
from tests.support import make_ctx

from harness.adapters.fake_model import FakeModel
from harness.core.router import CLARIFY, Clarify, Routed, Router
from harness.domain.context import StepContext
from harness.domain.decisions import RouteDecision
from harness.domain.errors import NotFound
from harness.domain.loop import AgentManifest
from harness.domain.results import Limits, ModelInputs
from harness.domain.types import Purpose


class _Agents:
    def names(self) -> list[str]:
        return ["patent", "research"]

    def get(self, name: str) -> AgentManifest:
        if name not in self.names():
            raise NotFound(name)
        return AgentManifest(
            name=name,
            purpose=f"{name} purpose",
            instructions="",
            phases=[],
            tools=[],
            skills=[],
            limits=Limits(),
        )

    def reload(self) -> None:
        return None


class _Scripted:
    """Answers each route call with a fixed decision and records what it was shown."""

    def __init__(self, agent: str, reason: str) -> None:
        self._decision = RouteDecision(agent=agent, reason=reason)
        self.seen: list[ModelInputs] = []

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        assert purpose is Purpose.ROUTE
        self.seen.append(inputs)
        return schema.model_validate(self._decision.model_dump())


async def test_three_prompts_route_to_research_patent_and_a_question() -> None:
    ctx = make_ctx(agent="router")
    router = Router(FakeModel(), _Agents())
    research = await router.route("Who already sells scheduling software?", ctx)
    patent = await router.route("Which inventions deserve a patent review?", ctx)
    assert research == Routed(agent="research", reason="keyword rules")
    assert isinstance(patent, Routed) and patent.agent == "patent"

    model = _Scripted(CLARIFY, "Do you want market research or a patent review?")
    unclear = await Router(model, _Agents()).route("Look at this", ctx)
    assert unclear == Clarify(question="Do you want market research or a patent review?")
    shown = model.seen[0].facts["agents"]
    assert [a["name"] for a in shown] == ["patent", "research"]
    assert shown[0]["purpose"] == "patent purpose"


async def test_unknown_agent_or_empty_question_still_asks_one_question() -> None:
    ctx = make_ctx(agent="router")
    for agent, reason in (("billing", "guess"), (CLARIFY, "  ")):
        out = await Router(_Scripted(agent, reason), _Agents()).route("hm", ctx)
        assert isinstance(out, Clarify) and "patent" in out.question and "research" in out.question


async def test_the_eval_runs_offline_from_recorded_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*_a: object, **_k: object) -> None:
        raise AssertionError("network used")

    monkeypatch.setattr(socket, "create_connection", no_network)
    labels = load_labels()
    prompts = load_prompts()
    assert len(prompts) >= 20
    assert {p.id for p in prompts} == set(labels.labels)
    assert labels.labeler == "opus"
    assert set(labels.labels.values()) <= {"research", "patent", CLARIFY}
    report = await run_eval(FakeModel(), prompts, labels)
    assert report.total == len(prompts)
    assert report.agreed + len(report.misses) == report.total
    text = format_report(report, labels)
    assert "agreement" in text and all(m.id in text for m in report.misses)
    json.loads((Path(__file__).parents[2] / "evals/routing/labels.json").read_text())
