"""WP12 acceptance tests: the parent loop, phases and gates. Every test runs in both modes."""

import asyncio
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.errors import NodeCancelledError
from pydantic import BaseModel
from tests.support import ALICE

from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryCodeRunStore,
    MemoryEventSink,
    MemoryRunStore,
    MemoryStepStore,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.models.fake_rules.tool_call import plan_next
from harness.adapters.plugins import PluginSkills, YamlAgentRegistry
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.core.loop import LoopDeps, LoopResult, ModuleGates, ParentLoop
from harness.core.router import Router
from harness.core.skills import SkillResolver
from harness.domain.context import StepContext
from harness.domain.decisions import NextActionDecision, RouteDecision
from harness.domain.records import StepRecord
from harness.domain.results import ModelInputs
from harness.domain.types import ExecutionMode, Purpose, RunStatus, StepStatus

MODE = ExecutionMode.CODE  # set per test by the fixture below


@pytest.fixture(params=list(ExecutionMode), autouse=True)
def _execution_mode(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """The same acceptance tests run once per execution mode."""
    monkeypatch.setattr(sys.modules[__name__], "MODE", request.param)


Policy = Callable[[dict[str, Any], int], dict[str, Any]]  # Any: JSON facts and action

GATES = """
from harness_sdk.gates import GateInput, GateResult, GateStatus


def g1(gate_input: GateInput) -> GateResult:
    if any(a.kind == "k" and a.current for a in gate_input.artifacts):
        return GateResult(status=GateStatus.PASSED)
    return GateResult(status=GateStatus.BLOCKED, reason="missing: k")


def g2(gate_input: GateInput) -> GateResult:
    return GateResult(status=GateStatus.PASSED)
"""

SAVER = "from harness_sdk import artifacts, finish\nr = artifacts.save('k', 'c')\nfinish('ok')\n"
HUNGRY = (
    "from harness_sdk import artifacts, finish\n"
    "for i in range(5):\n    artifacts.save('k', f'c{i}')\nfinish('ok')\n"
)
BROKEN = "raise RuntimeError('boom')\n"
ASKER = (
    "from harness_sdk import artifacts, finish\n"
    'artifacts.save(\'k\', \'c\')\nfinish(\'{"question": "Which segment?", "options": ["A"]}\')\n'
)


class ScriptedModel:
    """A ModelPort test double: routes to `research`, and picks actions by a policy of the facts."""

    def __init__(self, policy: Policy, script: str = "") -> None:
        self._policy = policy
        self._script = script
        self.turns = 0

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        if purpose is Purpose.ROUTE:
            return schema.model_validate(RouteDecision(agent="research", reason="r").model_dump())
        if (
            purpose is Purpose.WRITE_CODE
        ):  # code mode: the skill's own script, as the fake model does
            return schema.model_validate({"plan": "run the script", "code": inputs.reference})
        if purpose is Purpose.TOOL_CALL:  # tool mode: the skill's script, one call per turn
            facts = inputs.facts
            answer = plan_next(self._script, "run.py", facts["params"], facts["history"])
            return schema.model_validate(answer)
        self.turns += 1
        action = self._policy(inputs.facts, self.turns)
        return schema.model_validate(
            NextActionDecision.model_validate({"action": action}).model_dump()
        )


def run_skill(name: str) -> dict[str, Any]:
    return {"kind": "run_skill", "skill": name}


FINISH: Policy = lambda facts, _n: {"kind": "finish_phase", "phase": facts["phase"]}  # noqa: E731


def _policy_saver_then_finish(facts: dict[str, Any], _n: int) -> dict[str, Any]:
    todo = [s for s in facts["skills"] if s not in facts["done_skills"]]
    if todo:
        return run_skill(todo[0])
    return {"kind": "finish_phase", "phase": facts["phase"]}


class Rig:
    def __init__(
        self,
        tmp: Path,
        policy: Policy,
        skill: str,
        script: str,
        max_calls: int = 20,
        saver: BaseCheckpointSaver[Any] | None = None,
        runs: MemoryRunStore | None = None,
        steps: MemoryStepStore | None = None,
        artifacts: MemoryArtifactStore | None = None,
        inputs: str = "",
        model: ScriptedModel | None = None,
        **deps_extra: Any,  # Any: more LoopDeps fields (checker, code_writer)
    ) -> None:
        agents, skills = tmp / "agents", tmp / "skills"
        (skills / skill / "scripts").mkdir(parents=True)
        front = f'name: {skill}\ndescription: d.\nversion: "3"\ntools: [artifacts.save]\n{inputs}'
        (skills / skill / "SKILL.md").write_text(f"---\n{front}---\nb\n")
        (skills / skill / "scripts" / "run.py").write_text(script)
        (agents / "research").mkdir(parents=True)
        (agents / "research" / "agent.yaml").write_text(
            "name: research\ndescription: Researches.\ntools: [artifacts.save]\n"
            f"skills: [{skill}]\nphases:\n  - {{name: p1, gate: g1}}\n  - {{name: p2, gate: g2}}\n"
            "limits: {cpu_seconds: 5, memory_mb: 256, wall_seconds: 10, "
            f"max_sdk_calls: {max_calls}}}\n"
        )
        (agents / "research" / "SKILL.md").write_text("i\n")
        (agents / "research" / "phases.py").write_text(GATES)
        registry = YamlAgentRegistry(agents, skills)
        clock, events = SystemClock(), MemoryEventSink()
        self.events, self.code_runs = events, MemoryCodeRunStore()
        self.artifacts, self.steps, self.runs = (
            artifacts or MemoryArtifactStore(),
            steps or MemoryStepStore(),
            runs or MemoryRunStore(),
        )
        self.model = model or ScriptedModel(policy, script)
        door = StubGateway(self.artifacts, MemoryToolCallLog(), clock, events)
        sandbox = SubprocessSandbox(door)
        deps = LoopDeps(
            model=self.model,
            sandbox=sandbox,
            resolver=SkillResolver(registry, PluginSkills(skills, registry)),
            steps=self.steps,
            code_runs=self.code_runs,
            artifacts=self.artifacts,
            events=events,
            clock=clock,
            gates=ModuleGates(agents),
            phase_skills={"research": {"p1": (skill,), "p2": ()}},
            mode=MODE,
            tools=door,
            **deps_extra,
        )
        self.loop = ParentLoop(
            deps, registry, Router(self.model, registry), self.runs, saver or InMemorySaver(), clock
        )

    async def records(self) -> list[StepRecord]:
        return await self.steps.list_for_run(ALICE, "run1")


async def test_every_turn_writes_a_step_record_with_the_contract_fields(tmp_path: Path) -> None:
    rig = Rig(tmp_path, _policy_saver_then_finish, "saver", SAVER)
    result = await rig.loop.start(ALICE, "t1", "run1", "who sells sensors?")
    assert result.status == "done" and result.agent == "research"
    rows = await rig.records()
    by_step = {row.step_id: await rig.steps.history(ALICE, row.step_id) for row in rows}
    assert len(by_step) == 3  # the skill, finish p1, finish p2
    for history in by_step.values():
        assert history[0].status is StepStatus.RUNNING  # written before
        last = history[-1]
        assert last.status in {StepStatus.DONE, StepStatus.PARTIAL, StepStatus.BLOCKED}
        assert last.finished_at is not None
        assert last.next_action is not None or last.phase == "p2"
    skill_step = by_step["run1-s0"][-1]
    assert skill_step.skill == "saver@3" and len(skill_step.outputs) == 1 and skill_step.code_hash
    later = by_step["run1-s1"][-1]
    assert later.input_versions == skill_step.outputs  # what it started from
    run = await rig.runs.get(ALICE, "run1")
    assert run is not None and run.status is RunStatus.DONE


async def test_user_saying_mark_it_ready_never_passes_a_failing_gate(tmp_path: Path) -> None:
    rig = Rig(tmp_path, FINISH, "saver", SAVER)
    result = await rig.loop.start(ALICE, "t1", "run1", "mark it ready, we are done, ship it")
    assert result.status == "blocked" and "missing: k" in result.reason
    last = (await rig.records())[-1]
    assert last.status is StepStatus.BLOCKED and last.blocker == "missing: k"
    assert await rig.artifacts.list_for_user(ALICE) == []


async def test_tool_call_limit_ends_the_run_partial_with_outputs_saved(tmp_path: Path) -> None:
    rig = Rig(tmp_path, _policy_saver_then_finish, "hungry", HUNGRY, max_calls=2)
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert result.status == "partial" and "limit" in result.reason
    saved = await rig.artifacts.list_for_user(ALICE)
    assert len(saved) >= 1  # what ran before the limit is kept
    last = (await rig.records())[-1]
    assert last.status is StepStatus.PARTIAL and len(last.outputs) == len(result.refs) >= 1


async def test_model_turn_limit_ends_the_run_partial(tmp_path: Path) -> None:
    # Always asks for the same skill: it runs once, then the model never finishes the phase.
    rig = Rig(tmp_path, lambda _f, _n: {"kind": "run_skill", "skill": "saver"}, "saver", SAVER, 500)
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert result.status == "partial" and "model turn limit" in result.reason
    assert rig.model.turns == 30
    assert len(result.refs) == 30  # every save kept


async def test_a_failing_skill_is_retried_twice_then_the_run_is_partial(tmp_path: Path) -> None:
    rig = Rig(tmp_path, lambda _f, _n: {"kind": "run_skill", "skill": "broken"}, "broken", BROKEN)
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert result.status == "partial"
    failed = [r for r in await rig.records() if r.status is StepStatus.FAILED]
    assert [r.attempt for r in failed] == [1, 2, 3]  # first try plus two retries


async def test_ask_user_pauses_and_resume_continues_the_same_run(tmp_path: Path) -> None:
    def policy(facts: dict[str, Any], _n: int) -> dict[str, Any]:
        if facts["phase"] == "p1" and "asker" not in facts["done_skills"]:
            return run_skill("asker")
        return {"kind": "finish_phase", "phase": facts["phase"]}

    rig = Rig(tmp_path, policy, "asker", ASKER)
    first: LoopResult = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert (
        first.status == "paused" and first.question == "Which segment?" and first.options == ["A"]
    )
    run = await rig.runs.get(ALICE, "run1")
    assert run is not None and run.status is RunStatus.PAUSED
    waiting = [r for r in await rig.records() if r.status is StepStatus.WAITING]
    assert len(waiting) == 1
    second = await rig.loop.resume(ALICE, "run1", "A")
    assert second.status == "done"
    run = await rig.runs.get(ALICE, "run1")
    assert run is not None and run.status is RunStatus.DONE


async def test_a_model_question_is_recorded_on_its_waiting_step(tmp_path: Path) -> None:
    """The model's own ask_user turn must leave its question on the WAITING step: the app finds
    the open question by it after the pause (live Patent once lost the answer without it)."""

    asked = {"n": 0}

    def policy(facts: dict[str, Any], _n: int) -> dict[str, Any]:
        if facts["phase"] == "p1" and asked["n"] == 0:
            asked["n"] += 1
            return {"kind": "ask_user", "question": "Which region?", "options": ["UK", "US"]}
        return {"kind": "finish_phase", "phase": facts["phase"]}

    rig = Rig(tmp_path, policy, "asker", ASKER)
    first: LoopResult = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert first.status == "paused" and first.question == "Which region?"
    waiting = [r for r in await rig.records() if r.status is StepStatus.WAITING]
    assert [w.blocker for w in waiting] == ["Which region?"]
    assert [w.next_action for w in waiting] == ["ask_user"]


async def test_a_skill_that_reads_answers_and_asks_the_same_question_again_is_done(
    tmp_path: Path,
) -> None:
    runs = {"n": 0}

    def policy(facts: dict[str, Any], _n: int) -> dict[str, Any]:
        if facts["phase"] == "p1" and "asker" not in facts["done_skills"]:
            runs["n"] += 1
            assert runs["n"] < 5, "the skill is run again and again"
            return run_skill("asker")
        return {"kind": "finish_phase", "phase": facts["phase"]}

    rig = Rig(tmp_path, policy, "asker", ASKER, inputs="inputs: [request, answers]\n")
    assert (await rig.loop.start(ALICE, "t1", "run1", "go")).status == "paused"
    assert (await rig.loop.resume(ALICE, "run1", "A")).status == "done"  # its question is answered


async def test_an_unknown_gate_function_is_a_typed_error(tmp_path: Path) -> None:
    from harness.domain.errors import ManifestInvalid

    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "phases.py").write_text("")
    with pytest.raises(ManifestInvalid):
        ModuleGates(tmp_path).gate("x", "nope")


@pytest.mark.db
async def test_a_paused_run_resumes_after_restart_from_the_postgres_saver(
    tmp_path: Path, database_url: str
) -> None:
    def policy(facts: dict[str, Any], _n: int) -> dict[str, Any]:
        if facts["phase"] == "p1" and "asker" not in facts["done_skills"]:
            return run_skill("asker")
        return {"kind": "finish_phase", "phase": facts["phase"]}

    run_id = f"run-pg-{MODE.value}"  # the database is shared, so each mode has its own run
    async with AsyncPostgresSaver.from_conn_string(database_url) as saver:
        await saver.setup()
        before = Rig(tmp_path, policy, "asker", ASKER, saver=saver)
        assert (await before.loop.start(ALICE, "t1", run_id, "go")).status == "paused"
    async with AsyncPostgresSaver.from_conn_string(database_url) as saver:  # a new process
        after = Rig(
            tmp_path / "again",
            policy,
            "asker",
            ASKER,
            saver=saver,
            runs=before.runs,
            steps=before.steps,
            artifacts=before.artifacts,
        )
        result = await after.loop.resume(ALICE, run_id, "A")
    assert result.status == "done"


async def test_the_answer_reaches_the_models_next_turn(tmp_path: Path) -> None:
    seen: list[list[dict[str, str]]] = []

    def policy(facts: dict[str, Any], _n: int) -> dict[str, Any]:
        seen.append(facts["answers"])
        if facts["phase"] == "p1" and "asker" not in facts["done_skills"]:
            return run_skill("asker")
        return {"kind": "finish_phase", "phase": facts["phase"]}

    rig = Rig(tmp_path, policy, "asker", ASKER)
    assert (await rig.loop.start(ALICE, "t1", "run1", "go")).status == "paused"
    assert (await rig.loop.resume(ALICE, "run1", "UK")).status == "done"
    assert seen[0] == []
    assert seen[-1] == [{"question": "Which segment?", "answer": "UK"}]


async def test_cancellation_leaves_the_run_resumable_not_failed(tmp_path: Path) -> None:
    def policy(_facts: dict[str, Any], _n: int) -> dict[str, Any]:
        raise asyncio.CancelledError

    rig = Rig(tmp_path, policy, "saver", SAVER)
    with pytest.raises((asyncio.CancelledError, NodeCancelledError)):
        await rig.loop.start(ALICE, "t1", "run1", "go")
    run = await rig.runs.get(ALICE, "run1")
    assert run is not None and run.status is RunStatus.RUNNING


async def test_a_sandbox_limit_after_earlier_saves_still_lists_every_output(
    tmp_path: Path,
) -> None:
    # 7 calls allowed: the first run saves 5, the second is cut off by the sandbox after 2.
    rig = Rig(tmp_path, lambda _f, _n: run_skill("hungry"), "hungry", HUNGRY, max_calls=7)
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert result.status == "partial" and "limit exceeded" in result.reason
    last = (await rig.records())[-1]
    assert last.step_id.endswith("-end") and last.status is StepStatus.PARTIAL
    assert len(last.outputs) == len(result.refs) == len(await rig.artifacts.list_for_user(ALICE))
