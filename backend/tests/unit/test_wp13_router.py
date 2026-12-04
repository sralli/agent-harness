"""WP13 acceptance tests: router and routing eval."""

import json
import socket
from pathlib import Path

import pytest
from evals.routing.label import label_all
from evals.routing.run import (
    EvalError,
    EvalPrompt,
    LabelFile,
    format_report,
    load_labels,
    load_prompts,
    model_for_mode,
    run_eval,
)
from pydantic import BaseModel
from tests.support import make_ctx

from harness.adapters.fake_model import FakeModel
from harness.adapters.models import RecordingModel, RecordingStore, ReplayModel
from harness.core.router import CLARIFY, Clarify, Routed, Router
from harness.domain.context import StepContext
from harness.domain.decisions import RouteDecision
from harness.domain.errors import NotFound, ReplayMismatch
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
    assert isinstance(research, Routed) and research.agent == "research"
    assert isinstance(patent, Routed) and patent.agent == "patent"

    await check_model_question_reaches_the_user()


async def check_model_question_reaches_the_user() -> None:
    """The model answers clarify with a question; the router returns it unchanged."""
    model = _Scripted(CLARIFY, "Do you want market research or a patent review?")
    unclear = await Router(model, _Agents()).route("Look at this", make_ctx(agent="router"))
    assert unclear == Clarify(question="Do you want market research or a patent review?")
    shown = model.seen[0].facts["agents"]
    assert [a["name"] for a in shown] == ["patent", "research"]
    assert shown[0]["purpose"] == "patent purpose"


async def test_unknown_agent_or_empty_question_still_asks_one_question() -> None:
    await check_fallbacks_still_ask()


async def check_fallbacks_still_ask() -> None:
    ctx = make_ctx(agent="router")
    for agent, reason in (("billing", "guess"), (CLARIFY, "  ")):
        out = await Router(_Scripted(agent, reason), _Agents()).route("hm", ctx)
        assert isinstance(out, Clarify) and "patent" in out.question and "research" in out.question


async def test_the_eval_runs_offline_from_recorded_labels(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def no_network(*_a: object, **_k: object) -> None:
        raise AssertionError("network used")

    monkeypatch.setattr(socket, "create_connection", no_network)
    labels = load_labels()
    prompts = load_prompts()
    assert len(prompts) >= 20
    assert {p.id for p in prompts} == set(labels.labels)
    assert labels.labeler  # provenance is stated, even when it says unverified
    assert set(labels.labels.values()) <= {"research", "patent", CLARIFY}
    report = await run_eval(FakeModel(), prompts, labels)
    assert report.total == len(prompts)
    assert report.agreed + len(report.misses) == report.total
    text = format_report(report, labels)
    assert "agreement" in text and all(m.id in text for m in report.misses)
    # replay mode: answers recorded once are scored again with no model behind them
    store = RecordingStore(tmp_path)
    await run_eval(RecordingModel(FakeModel(), store), prompts, labels)
    replayed = await run_eval(ReplayModel(store), prompts, labels)
    assert replayed == report
    with pytest.raises(ReplayMismatch):
        await run_eval(ReplayModel(RecordingStore(tmp_path / "empty")), prompts, labels)
    json.loads((Path(__file__).parents[2] / "evals/routing/labels.json").read_text())


async def test_the_apps_fake_model_asks_when_neither_agent_fits() -> None:
    """R04: the rules the app runs on in fake mode route the 17 clear prompts (two are the brief's
    own examples) and ask on the 5 unclear ones, so the eval's fake row is 22/22."""
    report = await run_eval(
        model_for_mode("fake", Path("unused"), False), load_prompts(), load_labels()
    )
    assert (report.agreed, report.total, report.misses) == (22, 22, [])


async def test_the_eval_refuses_unlabeled_prompts_and_empty_input() -> None:
    labels = load_labels()
    with pytest.raises(EvalError):
        await run_eval(FakeModel(), [], labels)
    with pytest.raises(EvalError):
        await run_eval(FakeModel(), [EvalPrompt(id="zz", prompt="hi")], labels)


async def test_labelling_writes_one_label_per_prompt(tmp_path: Path) -> None:
    path = tmp_path / "labels.json"
    labels = await label_all(FakeModel(), path)
    written = LabelFile.model_validate_json(path.read_text())
    assert written.labels == labels
    assert set(labels) == {p.id for p in load_prompts()}
