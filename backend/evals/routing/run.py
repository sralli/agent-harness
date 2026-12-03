"""Score the router against recorded Opus labels. Offline: no network, no key.

Run: `cd backend && PYTHONPATH=src:. uv run python -m evals.routing.run`
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel

from harness.adapters.fake_model import FakeModel
from harness.core.router import CLARIFY, Clarify, Router
from harness.domain.context import StepContext
from harness.domain.errors import NotFound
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
        return self.agreed / self.total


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


async def run_eval(
    model: ModelPort,
    prompts: list[EvalPrompt],
    labels: LabelFile,
) -> EvalReport:
    router = Router(model, _Agents())
    misses: list[Miss] = []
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
        got = CLARIFY if isinstance(out, Clarify) else out.agent
        expected = labels.labels[p.id]
        if got != expected:
            misses.append(Miss(id=p.id, prompt=p.prompt, expected=expected, got=got))
    return EvalReport(total=len(prompts), agreed=len(prompts) - len(misses), misses=misses)


def format_report(report: EvalReport, labels: LabelFile) -> str:
    lines = [
        f"routing agreement with {labels.labeler} labels: "
        f"{report.agreed}/{report.total} = {report.agreement:.0%}"
    ]
    lines += [f"MISS {m.id}: expected {m.expected}, got {m.got}: {m.prompt}" for m in report.misses]
    return "\n".join(lines)


def main() -> None:
    labels = load_labels()
    report = asyncio.run(run_eval(FakeModel(), load_prompts(), labels))
    print(format_report(report, labels))


if __name__ == "__main__":
    main()
