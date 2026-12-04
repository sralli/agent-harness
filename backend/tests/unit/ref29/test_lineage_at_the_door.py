"""REF29: a model-written save carries what the run read, whether or not the code passed
`inputs`, so a change to a fixture the run read marks the artifact stale."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from tests.support import ALICE, BOB, app_agents
from tests.unit.test_wp12_loop import ScriptedModel, _policy_saver_then_finish  # pyright: ignore[reportPrivateUsage]

from harness.adapters.memory import (
    MemoryApprovalStore,
    MemoryArtifactStore,
    MemoryCodeRunStore,
    MemoryEventSink,
    MemoryEvidenceStore,
    MemoryStepStore,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.plugins.skills import PluginSkills
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools.registry import build_toolbox
from harness.adapters.tools.write_tools import artifact_id_for
from harness.core.changes import ChangeTracker, ImpactedInput, MemberImpacts, diff_versions
from harness.core.gateway import CallBudget, Gateway, backend_handlers
from harness.core.loop import LoopDeps, ModuleGates
from harness.core.loop.code_step import CodeStep
from harness.core.skills import SkillResolver
from harness.domain.context import StepContext
from harness.domain.records import (
    ArtifactRecord,
    CollectionMember,
    CollectionVersionRecord,
    RunRecord,
    StepRecord,
)
from harness.domain.types import (
    ArtifactStatus,
    EntityRef,
    Purpose,
    RunStatus,
    StepStatus,
    VersionRef,
)

ROOT = Path(__file__).resolve().parents[3]
T0 = datetime(2026, 1, 1, tzinfo=UTC)
NOTE = "notes/INV-1-self-calibration"
PUBLICATION = "SYN-US-1100001"

# model-written code: reads, saves with no `inputs=`, ends with prose
NO_INPUTS = f"""import json
from harness_sdk import artifacts, docs, finish, patents
note = docs.read(id="{NOTE}")["text"]
pub = patents.fetch(id="{PUBLICATION}")["text"]
ref = artifacts.save(kind="feature-matrix", content=json.dumps({{"n": len(note), "p": len(pub)}}))
finish("Saved the matrix for " + ref["artifact_id"])
"""
EXPLICIT = NO_INPUTS.replace(
    'content=json.dumps({"n": len(note), "p": len(pub)}))',
    'content=json.dumps({"n": len(note)}), inputs=[{"id": "INV-9"}, {"id": "' + NOTE + '"}])',
)


class Writer(ScriptedModel):
    """Answers WRITE_CODE with `code`."""

    def __init__(self, code: str) -> None:
        super().__init__(_policy_saver_then_finish)
        self.code = code

    async def decide(self, purpose: Purpose, inputs: Any, schema: Any, ctx: Any) -> Any:  # noqa: ANN401
        if purpose is Purpose.WRITE_CODE:
            return schema.model_validate({"plan": "write it", "code": self.code})
        return await super().decide(purpose, inputs, schema, ctx)


class Rig:
    def __init__(self, code: str) -> None:
        agents = app_agents()
        self.artifacts = MemoryArtifactStore()
        clock = SystemClock()
        self.log = MemoryToolCallLog()
        door = Gateway(
            backend_handlers(build_toolbox(ROOT / "fixtures", self.artifacts, clock)),
            self.log,
            CallBudget(1000),
            MemoryEvidenceStore(),
            clock,
            agents=agents,
        )
        self.steps = MemoryStepStore()
        deps = LoopDeps(
            model=Writer(code),
            sandbox=SubprocessSandbox(door),
            resolver=SkillResolver(agents, PluginSkills(ROOT / "skills", agents)),
            steps=self.steps,
            code_runs=MemoryCodeRunStore(),
            artifacts=self.artifacts,
            events=MemoryEventSink(),
            clock=clock,
            gates=ModuleGates(ROOT / "agents"),
            tools=door,
        )
        self.step = CodeStep(deps, agents.get("patent"))

    async def run(self, user: UUID = ALICE, run_id: str = "r1", step: str = "r1-matrix") -> None:
        ctx = StepContext(
            user_id=user,
            run_id=run_id,
            thread_id="t1",
            step_id=step,
            agent="patent",
            phase="compare",
        )
        base = StepRecord(
            step_id=step, run_id=run_id, thread_id="t1", user_id=user, agent="patent",
            phase="compare", status=StepStatus.RUNNING, started_at=T0,
        )  # fmt: skip
        state: Any = {"user_id": str(user), "thread_id": "t1", "run_id": run_id, "message": ""}
        record, _ = await self.step.run(state, ctx, base, "feature-matrix", None, {})
        assert record.status is StepStatus.DONE, record.blocker

    async def saved(self, user: UUID = ALICE) -> Any:  # noqa: ANN401
        (row,) = [r for r in await self.artifacts.list_for_user(user) if r.kind == "feature-matrix"]
        return row


async def test_a_save_without_inputs_gets_what_the_run_read() -> None:
    rig = Rig(NO_INPUTS)
    await rig.run()
    row = await rig.saved()
    ids = {i.id for i in row.inputs}
    assert {NOTE, "INV-1", PUBLICATION} <= ids  # the notes, the invention they name, the paper


async def test_explicit_inputs_stay_first_and_nothing_repeats() -> None:
    rig = Rig(EXPLICIT)
    await rig.run()
    row = await rig.saved()
    assert [i.id for i in row.inputs][:2] == ["INV-9", NOTE]
    assert len(row.inputs) == len(set(row.inputs))
    assert "INV-1" in {i.id for i in row.inputs}


async def test_the_tested_script_keeps_its_own_lineage() -> None:
    script = (ROOT / "skills" / "feature-matrix" / "scripts" / "run.py").read_text()
    rig = Rig(script)  # the fake model's answer: the skill's script unchanged
    await rig.run()
    row = await rig.saved()
    assert all(isinstance(i, EntityRef) for i in row.inputs)
    assert not any(i.id == NOTE for i in row.inputs)  # only what the script listed


def seed_row() -> ArtifactRecord:
    ctx = StepContext(
        user_id=ALICE, run_id="r1", thread_id="t1", step_id="r1-matrix", agent="patent", phase="p"
    )
    return ArtifactRecord(
        artifact_id=artifact_id_for(ctx, "seed"), version=1, kind="seed", user_id=ALICE,
        content="x", content_hash="h", created_at=T0,
    )  # fmt: skip


async def test_an_artifact_read_by_the_run_is_a_versioned_input() -> None:
    code = (
        "import json\nfrom harness_sdk import artifacts, finish\n"
        "earlier = artifacts.get(kind='seed')\n"
        "artifacts.save(kind='feature-matrix', content=json.dumps({'s': earlier['content']}))\n"
        "finish('done')\n"
    )
    rig = Rig(code)
    seed = seed_row()
    await rig.artifacts.save(seed)
    await rig.run()
    row = await rig.saved()
    assert VersionRef(id=seed.artifact_id, version=1) in row.inputs


async def test_another_persons_run_shares_nothing() -> None:
    rig = Rig(NO_INPUTS)
    await rig.run(ALICE, "r1", "r1-matrix")
    await rig.run(BOB, "r2", "r2-matrix")
    for user in (ALICE, BOB):
        rows = [r for r in await rig.artifacts.list_for_user(user) if r.kind == "feature-matrix"]
        assert len(rows) == 1 and {NOTE, "INV-1"} <= {i.id for i in rows[0].inputs}
    assert (await rig.saved(ALICE)).artifact_id != (await rig.saved(BOB)).artifact_id


async def test_a_change_to_what_the_run_read_marks_the_artifact_stale() -> None:
    rig = Rig(NO_INPUTS)
    await rig.run()
    row = await rig.saved()
    ref = VersionRef(id=row.artifact_id, version=row.version)
    await rig.steps.append(
        StepRecord(
            step_id="r1-matrix", run_id="r1", thread_id="t1", user_id=ALICE, agent="patent",
            phase="compare", status=StepStatus.DONE, outputs=[ref], started_at=T0, finished_at=T0,
        )
    )  # fmt: skip
    run = RunRecord(
        run_id="r1", thread_id="t1", user_id=ALICE, agent="patent", status=RunStatus.DONE,
        created_at=T0, updated_at=T0,
    )  # fmt: skip

    class Index:
        async def user_ids(self) -> list[UUID]:
            return [ALICE, BOB]

        async def runs_for_user(self, user_id: UUID) -> list[RunRecord]:
            return [run] if user_id == ALICE else []

    class Rechecks:
        async def start(
            self, user_id: UUID, thread_id: str, reason: str, stale: list[VersionRef]
        ) -> str:  # noqa: ARG002
            return "rc"

    tracker = ChangeTracker(
        MemberImpacts({"SYN-US-5100099": [ImpactedInput(input_id="INV-1", reason="closer art")]}),
        Index(), rig.artifacts, rig.steps, MemoryApprovalStore(), MemoryEventSink(), Rechecks(),
        SystemClock(),
    )  # fmt: skip
    old = CollectionVersionRecord(
        collection="w", version=1, members=[CollectionMember(member_id="a", member_hash="h")],
        members_hash="a", created_at=T0,
    )  # fmt: skip
    new = old.model_copy(
        update={
            "version": 2,
            "members": [
                *old.members,
                CollectionMember(member_id="SYN-US-5100099", member_hash="h"),
            ],
            "members_hash": "b",
        }
    )
    outcome = await tracker.apply(diff_versions(old, new))
    assert [r for w in outcome.work for r in w.artifacts] == [ref]
    stale = await rig.artifacts.get(ALICE, row.artifact_id)
    assert stale is not None and stale.status is ArtifactStatus.STALE
    assert json.loads(stale.content)["n"] > 0
