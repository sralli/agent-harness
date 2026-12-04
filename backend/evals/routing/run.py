"""Score the router against recorded Opus labels. Offline: no network, no key.

Run: `cd backend && PYTHONPATH=src:. uv run python -m evals.routing.run [--mode fake|replay|live]`
Live scores Haiku 5.5 (the `route` model); `--record` saves its answers for replay.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel

from harness.adapters.models import ClaudeModel, RecordingModel, RecordingStore, ReplayModel
from harness.adapters.models.fake_rules import register_fake_rules
from harness.core.models import FakeEngine, RuleRegistry
from harness.core.router import CLARIFY, Clarify, Router
from harness.domain.context import StepContext
from harness.domain.errors import HarnessError, NotFound
from harness.domain.loop import AgentManifest
from harness.domain.results import Limits
from harness.ports.model import ModelPort

HERE = Path(__file__).parent


class EvalPrompt(BaseModel):
    id: str
    prompt: str


class LabelFile(BaseModel):
    labeler: str
    recorded: str
    labels: dict[str, str]


class Miss(BaseModel):
    id: str
    prompt: str
    expected: str
    got: str


class EvalReport(BaseModel):
    total: int
    agreed: int
    misses: list[Miss]

    @property
    def agreement(self) -> float:
        return self.agreed / self.total  # run_eval refuses an empty prompt list


class _Agents:
    """The two agents the eval routes between, with the purposes the router shows the model."""

    _PURPOSES = {
        "research": "Explains who already solves a problem and what customers say is missing.",
        "patent": "Finds inventions worth review, explains why, prepares disclosure documents.",
    }

    def names(self) -> list[str]:
        return sorted(self._PURPOSES)

    def get(self, name: str) -> AgentManifest:
        if name not in self._PURPOSES:
            raise NotFound(f"agent {name}")
        return AgentManifest(
            name=name,
            purpose=self._PURPOSES[name],
            instructions="",
            phases=[],
            tools=[],
            skills=[],
            limits=Limits(cpu_seconds=1, memory_mb=1, wall_seconds=1.0, max_sdk_calls=1),
        )

    def reload(self) -> None:
        return None


def load_prompts(path: Path = HERE / "prompts.json") -> list[EvalPrompt]:
    return [EvalPrompt.model_validate(x) for x in json.loads(path.read_text())]


def load_labels(path: Path = HERE / "labels.json") -> LabelFile:
    return LabelFile.model_validate_json(path.read_text())


class EvalError(HarnessError):
    """The eval inputs are unusable (no prompts, or a prompt without a label)."""


async def route_all(model: ModelPort, prompts: list[EvalPrompt]) -> dict[str, str]:
    """Route every prompt; the answer is an agent name or `clarify`."""
    router = Router(model, _Agents())
    answers: dict[str, str] = {}
    for p in prompts:
        ctx = StepContext(
            user_id=UUID(int=1),
            run_id="eval",
            thread_id="eval",
            step_id=p.id,
            agent="router",
            phase="route",
        )
        out = await router.route(p.prompt, ctx)
        answers[p.id] = CLARIFY if isinstance(out, Clarify) else out.agent
    return answers


async def run_eval(model: ModelPort, prompts: list[EvalPrompt], labels: LabelFile) -> EvalReport:
    if not prompts:
        raise EvalError("no prompts to evaluate")
    unlabeled = [p.id for p in prompts if p.id not in labels.labels]
    if unlabeled:
        raise EvalError(f"prompts without a label: {unlabeled}")
    answers = await route_all(model, prompts)
    misses = [
        Miss(id=p.id, prompt=p.prompt, expected=labels.labels[p.id], got=answers[p.id])
        for p in prompts
        if answers[p.id] != labels.labels[p.id]
    ]
    return EvalReport(total=len(prompts), agreed=len(prompts) - len(misses), misses=misses)


def format_report(report: EvalReport, labels: LabelFile) -> str:
    lines = [
        f"routing agreement with {labels.labeler} labels: "
        f"{report.agreed}/{report.total} = {report.agreement:.0%}"
    ]
    lines += [f"MISS {m.id}: expected {m.expected}, got {m.got}: {m.prompt}" for m in report.misses]
    return "\n".join(lines)


def model_for_mode(mode: str, recordings: Path, record: bool) -> ModelPort:
    """fake: keyword rules (offline default). replay: recorded answers. live: Haiku for route."""
    if mode == "fake":
        registry = RuleRegistry()
        register_fake_rules(registry)  # the same rules the app runs on in fake mode
        return FakeEngine(registry)
    store = RecordingStore(recordings)
    if mode == "replay":
        return ReplayModel(store)
    if mode == "live":
        live = ClaudeModel()
        return RecordingModel(live, store) if record else live
    raise EvalError(f"unknown mode {mode!r}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["fake", "replay", "live"], default="fake")
    parser.add_argument("--recordings", type=Path, default=HERE / "recordings")
    parser.add_argument("--record", action="store_true", help="live mode: record each answer")
    args = parser.parse_args(argv)
    labels = load_labels()
    model = model_for_mode(args.mode, args.recordings, args.record)
    report = asyncio.run(run_eval(model, load_prompts(), labels))
    print(format_report(report, labels))


if __name__ == "__main__":
    main()
