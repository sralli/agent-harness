"""REF2: the tool door raises the approval; the loop pauses on it and resumes with the decision.

Runs in both execution modes (REF6): the door, not the mode, decides approvals."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel
from tests.support import ALICE

from harness.adapters.memory import (
    MemoryApprovalStore,
    MemoryArtifactStore,
    MemoryCodeRunStore,
    MemoryEventSink,
    MemoryEvidenceStore,
    MemoryRunStore,
    MemoryStepStore,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.models.fake_rules.tool_call import plan_next
from harness.adapters.plugins import PluginSkills, YamlAgentRegistry
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools import build_toolbox
from harness.core.approvals import ApprovalService, SendApprovalRaiser
from harness.core.gateway import CallBudget, Gateway, backend_handlers
from harness.core.loop import LoopDeps, ModuleGates, ParentLoop
from harness.core.loop.turns import TurnRunner
from harness.core.router import Router
from harness.core.skills import SkillResolver
from harness.domain.context import StepContext
from harness.domain.decisions import NextActionDecision, RouteDecision
from harness.domain.results import ModelInputs
from harness.domain.types import (
    ApprovalStatus,
    ExecutionMode,
    Purpose,
    StepStatus,
    ToolOutcome,
    VersionRef,
)

BACKEND = Path(__file__).resolve().parents[3]
SCRIPT = (
    "import json\nfrom harness_sdk import artifacts, packets, finish\n"
    "p = artifacts.save('packet', json.dumps({'readiness': 'ready'}))\n"
    "packets.request_send(packet_id=p['artifact_id'], version=p['version'])\n"
    "finish('requested')\n"
)
GATES = (
    "from harness_sdk.gates import GateInput, GateResult, GateStatus\n"
    "def g(i: GateInput) -> GateResult:\n    return GateResult(status=GateStatus.PASSED)\n"
)


MODE = ExecutionMode.CODE  # set per test by the fixture below


@pytest.fixture(params=list(ExecutionMode), autouse=True)
def _execution_mode(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys.modules[__name__], "MODE", request.param)


class Ids:
    def __init__(self) -> None:
        self.n = 0

    def new_id(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}_{self.n}"


class Model:
    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        if purpose is Purpose.ROUTE:
            return schema.model_validate(RouteDecision(agent="patent", reason="r").model_dump())
        if purpose is Purpose.TOOL_CALL:
            facts = inputs.facts
            answer = plan_next(SCRIPT, "run.py", facts["params"], facts["history"])
            return schema.model_validate(answer)
        if purpose is Purpose.WRITE_CODE:  # code mode: the skill's own script
            return schema.model_validate({"plan": "run the script", "code": inputs.reference})
        todo = [s for s in inputs.facts["skills"] if s not in inputs.facts["done_skills"]]
        action: dict[str, Any] = (
            {"kind": "run_skill", "skill": todo[0]}
            if todo
            else {"kind": "finish_phase", "phase": inputs.facts["phase"]}
        )
        return schema.model_validate(
            NextActionDecision.model_validate({"action": action}).model_dump()
        )


class Rig:
    def __init__(self, tmp: Path) -> None:
        agents, skills = tmp / "agents", tmp / "skills"
        (skills / "ask-send" / "scripts").mkdir(parents=True)
        (skills / "ask-send" / "SKILL.md").write_text(
            '---\nname: ask-send\ndescription: d.\nversion: "1"\n'
            "tools: [artifacts.save, packets.request_send]\n---\nb\n"
        )
        (skills / "ask-send" / "scripts" / "run.py").write_text(SCRIPT)
        (agents / "patent").mkdir(parents=True)
        (agents / "patent" / "agent.yaml").write_text(
            "name: patent\ndescription: Patents.\ntools: [artifacts.save, packets.request_send]\n"
            "skills: [ask-send]\nphases:\n  - {name: handoff, gate: g}\n"
            "limits: {cpu_seconds: 5, memory_mb: 256, wall_seconds: 10, max_sdk_calls: 20}\n"
        )
        (agents / "patent" / "SKILL.md").write_text("i\n")
        (agents / "patent" / "phases.py").write_text(GATES)
        registry = YamlAgentRegistry(agents, skills)
        clock = SystemClock()
        self.artifacts, self.steps = MemoryArtifactStore(), MemoryStepStore()
        self.store = MemoryApprovalStore()
        self.service = ApprovalService(self.store, clock, Ids())
        handlers = backend_handlers(build_toolbox(BACKEND / "fixtures", self.artifacts, clock))
        self.door = Gateway(
            handlers, MemoryToolCallLog(), CallBudget(50), MemoryEvidenceStore(), clock,
            approvals=SendApprovalRaiser(self.service, self.artifacts),
            agents=registry,
        )  # fmt: skip
        events = MemoryEventSink()
        deps = LoopDeps(
            model=Model(),
            sandbox=SubprocessSandbox(self.door),
            resolver=SkillResolver(registry, PluginSkills(skills, registry)),
            steps=self.steps,
            code_runs=MemoryCodeRunStore(),
            artifacts=self.artifacts,
            events=events,
            clock=clock,
            gates=ModuleGates(agents),
            phase_skills={"patent": {"handoff": ("ask-send",)}},
            approvals=self.service,
            mode=MODE,
            tools=self.door,
        )
        self.deps, self.registry = deps, registry
        self.loop = ParentLoop(
            deps, registry, Router(Model(), registry), MemoryRunStore(), InMemorySaver(), clock
        )


async def test_door_raises_a_pending_approval_and_the_loop_pauses_on_it(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    paused = await rig.loop.start(ALICE, "t1", "run1", "send it")
    assert paused.status == "paused" and paused.approval is not None
    assert paused.options == ["approve", "reject"]
    assert len(paused.refs) >= 1  # a paused run still reports what it saved
    (row,) = await rig.store.list_pending(ALICE, "t1")
    assert row.approval_id == paused.approval.approval_id
    assert row.fingerprint == paused.approval.fingerprint
    assert row.packet_version == 1 and row.recipient == "counsel"
    assert row.action["tool"] == "packets.request_send"
    calls = await rig.door._log.list_for_run(ALICE, "run1")  # pyright: ignore[reportPrivateUsage]
    assert [c.outcome for c in calls if c.tool == "packets.request_send"] == [
        ToolOutcome.APPROVAL_REQUIRED
    ]


async def test_resume_with_approve_records_the_decision_and_continues(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    await rig.loop.start(ALICE, "t1", "run1", "send it")
    done = await rig.loop.resume(ALICE, "run1", "approve")
    assert done.status == "done"
    assert await rig.store.list_pending(ALICE, "t1") == []
    rows = [r for r in await rig.steps.list_for_run(ALICE, "run1") if r.step_id.endswith("-ask")]
    assert rows[-1].status is StepStatus.DONE
    approved = [
        a
        for a in rig.store._rows.values()  # pyright: ignore[reportPrivateUsage]
    ]
    assert [a.status for a in approved] == [ApprovalStatus.APPROVED]


async def test_resume_with_reject_ends_the_step_and_sends_nothing(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    await rig.loop.start(ALICE, "t1", "run1", "send it")
    await rig.loop.resume(ALICE, "run1", "reject")
    rows = list(rig.store._rows.values())  # pyright: ignore[reportPrivateUsage]
    assert [a.status for a in rows] == [ApprovalStatus.REJECTED]
    ended = [r for r in await rig.steps.list_for_run(ALICE, "run1") if r.step_id.endswith("-ask")]
    last = (await rig.steps.history(ALICE, ended[-1].step_id))[-1]
    assert last.status is StepStatus.BLOCKED and "rejected" in (last.blocker or "")


async def test_an_answer_that_is_not_a_decision_asks_again(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    await rig.loop.start(ALICE, "t1", "run1", "send it")
    again = await rig.loop.resume(ALICE, "run1", "maybe")
    assert again.status == "paused" and again.approval is not None
    assert len(await rig.store.list_pending(ALICE, "t1")) == 1


async def test_an_edit_to_the_packet_cancels_the_pending_approval(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    paused = await rig.loop.start(ALICE, "t1", "run1", "send it")
    assert paused.approval is not None
    packet = VersionRef.model_validate(
        dict(zip(("id", "version"), paused.approval.packet.split("@"), strict=True))
    )
    cancelled = await rig.service.cancel_for_stale_packet(ALICE, packet)
    assert cancelled == [paused.approval.approval_id]
    await rig.loop.resume(ALICE, "run1", "approve")  # too late: the action no longer exists
    rows = list(rig.store._rows.values())  # pyright: ignore[reportPrivateUsage]
    assert [a.status for a in rows] == [ApprovalStatus.CANCELLED]
    ended = [r for r in await rig.steps.list_for_run(ALICE, "run1") if r.step_id.endswith("-ask")]
    last = (await rig.steps.history(ALICE, ended[-1].step_id))[-1]
    assert last.status is StepStatus.BLOCKED and "no longer pending" in (last.blocker or "")


async def test_a_missing_packet_is_a_failed_call_not_an_approval(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    ctx = StepContext(
        user_id=ALICE, run_id="r9", thread_id="t9", step_id="s", agent="patent", phase="handoff"
    )
    res = await rig.door.call(ctx, "packets.request_send", {"packet_id": "nope", "version": 1})
    assert res.outcome is ToolOutcome.FAILED and await rig.store.list_pending(ALICE, None) == []


async def test_deciding_twice_with_the_same_verdict_is_not_a_packet_change(tmp_path: Path) -> None:
    """A resumed node can run its decision again after a crash: same verdict, same outcome."""
    rig = Rig(tmp_path)
    paused = await rig.loop.start(ALICE, "t1", "run1", "send it")
    assert paused.approval is not None
    runner = TurnRunner(rig.deps, rig.registry.get("patent"))
    ref = paused.approval.model_dump()
    assert await runner._decide(ALICE, ref, "approve") is None  # pyright: ignore[reportPrivateUsage]
    assert await runner._decide(ALICE, ref, "approve") is None  # pyright: ignore[reportPrivateUsage]
    other = await runner._decide(ALICE, ref, "reject")  # pyright: ignore[reportPrivateUsage]
    assert other is not None and "could not be decided" in other
