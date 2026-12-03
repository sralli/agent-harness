"""R51 through the parent loop: the model picks `spawn_checks`, workers run in parallel."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from tests.support import ALICE
from tests.unit.test_wp12_loop import ScriptedModel

from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryCodeRunStore,
    MemoryEventSink,
    MemoryRunStore,
    MemoryStepStore,
    MemorySubtaskStore,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.plugins import PluginSkills, YamlAgentRegistry
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.core.loop import PHASE_SKILLS, LoopDeps, ModuleGates, ParentLoop
from harness.core.router import Router
from harness.core.skills import SkillResolver
from harness.core.subagents import DoneOutcome, GraphSubagentRunner, MergedChecks, SafeWorker
from harness.domain.context import StepContext
from harness.domain.keys import stable_hash
from harness.domain.loop import SubagentBrief
from harness.domain.results import Limits
from harness.domain.types import RunStatus

GATES = """
from harness_sdk.gates import GateInput, GateResult, GateStatus


def g(gate_input: GateInput) -> GateResult:
    return GateResult(status=GateStatus.PASSED)
"""


def _brief(name: str) -> dict[str, Any]:  # Any: the JSON the model returns
    body = SubagentBrief(
        subtask_id=stable_hash(name),
        objective=name,
        inputs=[],
        boundaries=["read-only"],
        acceptance=["one result"],
        budget=Limits(),
        result_schema="summarize",
    )
    return body.model_dump(mode="json")


def _policy(facts: dict[str, Any], _turn: int) -> dict[str, Any]:  # Any: JSON facts and action
    if not facts.get("spawned") and facts["phase"] == "p1":
        return {"kind": "spawn_checks", "briefs": [_brief(f"company-{i}") for i in range(4)]}
    return {"kind": "finish_phase", "phase": facts["phase"]}


class Parallel:
    def __init__(self) -> None:
        self.barrier = asyncio.Barrier(4)

    async def execute(self, ctx: StepContext, brief: SubagentBrief) -> dict[str, object]:
        await asyncio.wait_for(self.barrier.wait(), 2)  # returns only if all four run together
        return {"summary": brief.objective}


async def test_the_parent_loop_spawns_four_parallel_checks_and_records_the_merge(
    tmp_path: Path,
) -> None:
    agents, skills = tmp_path / "agents", tmp_path / "skills"
    skills.mkdir()
    (agents / "research").mkdir(parents=True)
    (agents / "research" / "agent.yaml").write_text(
        "name: research\ndescription: Researches.\ntools: [artifacts.save]\nskills: []\n"
        "phases:\n  - {name: p1, gate: g}\n  - {name: p2, gate: g}\n"
        "limits: {cpu_seconds: 5, memory_mb: 256, wall_seconds: 10, max_sdk_calls: 20}\n".replace(
            "\n", "\n"
        )
    )
    (agents / "research" / "SKILL.md").write_text("i\n")
    (agents / "research" / "phases.py").write_text(GATES)
    registry = YamlAgentRegistry(agents, skills)
    clock, events = SystemClock(), MemoryEventSink()
    artifacts, steps, runs = MemoryArtifactStore(), MemoryStepStore(), MemoryRunStore()
    model = ScriptedModel(_policy)
    runner = GraphSubagentRunner(
        SafeWorker(Parallel()), _NoExcerpts(), MemorySubtaskStore(), artifacts, events, clock
    )
    deps = LoopDeps(
        model=model,
        sandbox=SubprocessSandbox(StubGateway(artifacts, MemoryToolCallLog(), clock, events)),
        resolver=SkillResolver(registry, PluginSkills(skills, registry)),
        steps=steps,
        code_runs=MemoryCodeRunStore(),
        artifacts=artifacts,
        events=events,
        clock=clock,
        gates=ModuleGates(agents),
        phase_skills={**PHASE_SKILLS, "research": {"p1": (), "p2": ()}},
        subagents=runner,
    )
    loop = ParentLoop(deps, registry, Router(model, registry), runs, InMemorySaver(), clock)
    result = await loop.start(ALICE, "t1", "run1", "who sells sensors?")
    assert result.status == RunStatus.DONE.value
    spawn = next(r for r in await steps.list_for_run(ALICE, "run1") if r.outputs)
    (ref,) = spawn.outputs
    row = await artifacts.get(ALICE, ref.id, ref.version)
    assert row is not None
    merged = MergedChecks.model_validate_json(row.content)
    assert len(merged.outcomes) == 4 and all(isinstance(o, DoneOutcome) for o in merged.outcomes)


class _NoExcerpts:
    async def text(self, user_id: object, excerpt_id: str) -> str | None:
        return None
