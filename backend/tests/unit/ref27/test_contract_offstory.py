"""REF27: the three reference scripts the demo story does not reach also pass their contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.support import ALICE, make_ctx
from tests.unit.ref27.support import LEGAL, NOBODY, SKILLS
from tests.workflow.test_wp19_patent_skills_b import DoorStub

from harness.adapters.memory import MemoryArtifactStore, MemoryEvidenceStore, SystemClock
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools import FaultSwitches, build_toolbox
from harness.api.wiring import BACKEND
from harness.core.loop.step_checks import CheckFailure, ContractChecker
from harness.domain.results import CodeRunResult, Limits
from harness.domain.types import CodeRunStatus

CTX = make_ctx(agent="patent")
LIMITS = Limits(max_sdk_calls=60, wall_seconds=30, cpu_seconds=20)
TOOLS = (
    "docs.list", "docs.read", "patents.search", "patents.fetch", "artifacts.save",
    "artifacts.get", "forms.fill", "forms.validate", "packets.build", "packets.request_send",
)  # fmt: skip


class Rig:
    def __init__(self) -> None:
        self.store = MemoryArtifactStore()
        box = build_toolbox(BACKEND / "fixtures", self.store, SystemClock(), FaultSwitches())
        self.door = DoorStub(box)

    async def run(
        self, name: str, params: dict[str, object] | None = None, tail: str = ""
    ) -> CodeRunResult:
        scripts: Path = BACKEND / "skills" / name / "scripts"
        prefix = "PARAMS = " + repr(params) + "\n" if params is not None else ""
        code = prefix + (scripts / "run.py").read_text() + tail
        out = await SubprocessSandbox(self.door).run(
            CTX, code, ["harness_sdk"], LIMITS, TOOLS, scripts
        )  # type: ignore[arg-type]
        assert out.status is CodeRunStatus.OK, out.error
        return out

    async def check(self, name: str, run: CodeRunResult) -> list[CheckFailure]:
        checker = ContractChecker(self.store, MemoryEvidenceStore(), LEGAL, NOBODY)
        return await checker.check(CTX, SKILLS.load(name), run)


@pytest.fixture
def rig() -> Rig:
    return Rig()


async def test_demo_echo_passes(rig: Rig) -> None:
    assert await rig.check("demo-echo", await rig.run("demo-echo")) == []


async def test_partial_result_report_passes_and_a_bad_status_fails(rig: Rig) -> None:
    tail = "\nrun(['a', 'b'], ['a'], {'b': 'not in the notes'})\n"
    run = await rig.run("partial-result-report", None, tail)
    assert await rig.check("partial-result-report", run) == []
    row = await rig.store.list_for_user(ALICE)
    body = json.loads(row[0].content)
    await rig.store.save(row[0].model_copy(update={
        "version": row[0].version + 1,
        "content": json.dumps({**body, "status": "mostly", "missing": [{"item": "b"}]}),
    }))  # fmt: skip
    call = run.calls[0]
    bumped = call.model_copy(update={"result": call.result.model_copy(
        update={"data": {**call.result.data, "version": row[0].version + 1}})})  # fmt: skip
    out = await rig.check("partial-result-report", run.model_copy(update={"calls": [bumped]}))
    assert {f.check for f in out} == {"contract.rule.enum", "contract.missing_key"}
    assert any("'b'" in f.detail or "[b]" in f.detail for f in out)


async def test_request_handoff_passes_and_a_blocked_row_needs_its_reason(rig: Rig) -> None:
    selected = ["INV-1", "INV-4"]
    filled = await rig.run("fill-disclosure-forms", {"selected": selected})
    forms = {f["candidate"]: f["form_ids"] for f in json.loads(str(filled.result))["forms"]}
    await rig.run("validate-fields", {"forms": forms})
    built = await rig.run("build-counsel-packet", {"selected": selected})
    items = [
        {"candidate": p["candidate"], "packet_id": p["packet_id"], "version": p["version"]}
        for p in json.loads(str(built.result))["packets"]
    ]
    run = await rig.run("request-handoff", {"packets": items})
    assert await rig.check("request-handoff", run) == []
    saved = [r for r in await rig.store.list_for_user(ALICE) if r.kind == "handoff-request"]
    rows = json.loads(saved[0].content)
    assert {r["status"] for r in rows} == {"blocked", "approval_requested"}
    for r in rows:
        r.pop("reason", None)
    await rig.store.save(saved[0].model_copy(update={
        "version": saved[0].version + 1, "content": json.dumps(rows),
    }))  # fmt: skip
    call = next(c for c in run.calls if c.tool == "artifacts.save")
    bumped = call.model_copy(update={"result": call.result.model_copy(
        update={"data": {**call.result.data, "version": saved[0].version + 1}})})  # fmt: skip
    out = await rig.check("request-handoff", run.model_copy(update={"calls": [bumped]}))
    assert [f.check for f in out] == ["contract.missing_key"]
    assert "INV-4" in out[0].detail and "reason" in out[0].detail
