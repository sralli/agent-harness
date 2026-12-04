"""REF28: rejected attempts leave nothing behind, asks and approvals meet the contract, the step's
budgets hold, and the code table counts each step run on its own."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from tests.support import ALICE, make_ctx
from tests.unit.ref26.test_agentic_code import (
    SAVER,
    Spy,
    Writer,
    _job,  # pyright: ignore[reportPrivateUsage]
    _rig,  # pyright: ignore[reportPrivateUsage]
    _skill_step,  # pyright: ignore[reportPrivateUsage]
)

from harness.adapters.memory import MemoryApprovalStore, MemoryArtifactStore, MemoryCodeRunStore
from harness.api.code_summary import ASKED, LIMIT, CodeRow, code_rows, step_counts, totals
from harness.core.approvals import ApprovalService
from harness.core.loop.attempt_cleanup import RejectedAttempts
from harness.core.loop.code_writer import StepCodeWriter
from harness.core.loop.run_results import refs_of
from harness.core.loop.step_checks import CheckFailure
from harness.domain.errors import SandboxViolation
from harness.domain.loop import AgentManifest
from harness.domain.records import ApprovalRecord, ArtifactRecord, CodeRunRecord, StepRecord
from harness.domain.results import CodeRunResult, Limits, SdkCall, ToolResult
from harness.domain.types import (
    ApprovalStatus,
    ArtifactStatus,
    CodeRunStatus,
    CodeSource,
    StepStatus,
    ToolOutcome,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SAVE_BAD = "from harness_sdk import artifacts, finish\nartifacts.save('k', 'bad')\nfinish('ok')\n"
SAVE_GOOD = "from harness_sdk import artifacts, finish\nartifacts.save('k', 'good')\nfinish('ok')\n"


def call(tool: str, data: dict[str, Any], outcome: ToolOutcome = ToolOutcome.OK) -> SdkCall:
    result = ToolResult(tool=tool, outcome=outcome, call_key=f"k-{tool}", data=data)
    return SdkCall(position=0, tool=tool, args={}, result=result)


def result_of(*calls: SdkCall, status: CodeRunStatus = CodeRunStatus.OK) -> CodeRunResult:
    return CodeRunResult(code_hash="h", status=status, calls=list(calls))


def manifest() -> AgentManifest:
    return AgentManifest(
        name="a", purpose="p", instructions="i", phases=[], tools=[], skills=[], limits=Limits()
    )


# item 2: a rejected attempt leaves nothing current behind


def test_a_read_is_not_a_save() -> None:
    read = call("artifacts.get", {"artifact_id": "a1", "version": 3, "kind": "k", "content": "x"})
    save = call("artifacts.save", {"artifact_id": "a2", "version": 1})
    failed = call("artifacts.save", {"artifact_id": "a9", "version": 1}, ToolOutcome.FAILED)
    assert refs_of(result_of(read, save, failed)) == ["a2@1"]


async def test_only_the_deciding_attempts_work_is_the_steps_output(tmp_path: Path) -> None:
    model = Writer([SAVE_BAD, SAVE_GOOD])
    rig = _rig(tmp_path, model, checker=Spy([[CheckFailure("contract.x", "bad content")]]))
    result = await rig.loop.start(ALICE, "t1", "run1", "go")
    assert result.status == "done" and len(model.writes) == 2
    step = _skill_step(await rig.records())
    rows = {r.content: r for r in await rig.artifacts.list_for_user(ALICE)}
    assert [o.id for o in step.outputs] == [rows["good"].artifact_id]  # not the rejected save
    assert rows["good"].status is ArtifactStatus.CURRENT
    assert rows["bad"].status is ArtifactStatus.STALE
    assert rows["bad"].stale_reason is not None and "superseded" in rows["bad"].stale_reason
    assert result.refs == [f"{rows['good'].artifact_id}@1"]


async def test_the_same_content_saved_again_stays_current(tmp_path: Path) -> None:
    model = Writer([SAVER, SAVER])  # the second attempt saves what the first did
    rig = _rig(tmp_path, model, checker=Spy([[CheckFailure("contract.x", "again")]]))
    assert (await rig.loop.start(ALICE, "t1", "run1", "go")).status == "done"
    rows = await rig.artifacts.list_for_user(ALICE)
    assert [r.status for r in rows if r.version == 1] == [ArtifactStatus.CURRENT]


# item 2: covers_intake reads this thread's intake records only


async def test_intake_records_of_other_threads_are_not_asked_for() -> None:
    from tests.unit.ref27.support import LEGAL

    from harness.adapters.memory import MemoryEvidenceStore, MemoryRunStore, MemoryStepStore
    from harness.core.loop.step_checks import ContractChecker
    from harness.core.loop.thread_outputs import ThreadOutputs
    from harness.domain.records import RunRecord

    artifacts, runs, steps = MemoryArtifactStore(), MemoryRunStore(), MemoryStepStore()
    for inv, thread in (("INV-1", "t-mine"), ("INV-2", "t-other")):
        content = json.dumps({"invention_id": inv})
        await artifacts.save(
            ArtifactRecord(
                artifact_id=f"art-{inv}",
                version=1,
                kind=f"invention-record-{inv.lower()}",
                user_id=ALICE,
                content=content,
                content_hash=inv,
                created_at=NOW,
            )  # fmt: skip
        )
        run = RunRecord.model_validate(
            {"run_id": f"r-{thread}", "thread_id": thread, "user_id": ALICE, "agent": "patent",
             "status": "done", "created_at": NOW, "updated_at": NOW}
        )  # fmt: skip
        await runs.put(run)
        await steps.append(
            StepRecord(
                step_id=f"s-{thread}",
                run_id=run.run_id,
                thread_id=thread,
                user_id=ALICE,
                agent="patent",
                phase="intake",
                status=StepStatus.DONE,
                started_at=NOW,
                outputs=[{"id": f"art-{inv}", "version": 1}],  # pyright: ignore[reportArgumentType]
            )  # fmt: skip
        )
    checker = ContractChecker(artifacts, MemoryEvidenceStore(), LEGAL, ThreadOutputs(runs, steps))
    ids = await checker._intake_ids(make_ctx(thread_id="t-mine"))  # pyright: ignore[reportPrivateUsage]
    assert ids == ["INV-1"]


# item 3: an accepted question or approval still meets the contract


async def test_a_question_with_a_bad_artifact_already_saved_is_sent_back() -> None:
    q = CodeRunResult(
        code_hash="h", status=CodeRunStatus.OK, calls=[],
        result=json.dumps({"question": "Which geography?", "options": []}),
    )  # fmt: skip
    job = _job("Gets one question.", ["answers"], [])
    spy = Spy([[CheckFailure("contract.rule.enum", "saved status is wrong")]])
    writer = StepCodeWriter(Writer([SAVER]), spy, manifest())
    got = await writer.verdict(job, q, 2)
    assert [f.check for f in got] == ["contract.rule.enum"]
    assert await writer.verdict(job, q, 3) == []  # no attempts left: the question stands


async def test_an_approval_with_a_bad_artifact_is_sent_back() -> None:
    raised = call(
        "packets.request_send",
        {"approval_id": "apr_1", "fingerprint": "f", "packet": "p@1", "recipient": "r"},
        ToolOutcome.APPROVAL_REQUIRED,
    )
    spy = Spy([[CheckFailure("contract.shape", "the packet is empty")]])
    writer = StepCodeWriter(Writer([SAVER]), spy, manifest())
    got = await writer.verdict(_job("Builds a packet.", [], []), result_of(raised), 1)
    assert [f.check for f in got] == ["contract.shape"]


async def test_a_rejected_attempts_approval_is_cancelled_never_left_pending() -> None:
    store = MemoryApprovalStore()
    await store.put(
        ApprovalRecord(
            approval_id="apr_1",
            user_id=ALICE,
            run_id="r",
            thread_id="t",
            step_id="s",
            agent="patent",
            tool="packets.request_send",
            recipient="counsel",
            packet_id="p",
            packet_version=1,
            action={},
            fingerprint="f",
            requested_at=NOW,
        )  # fmt: skip
    )

    class Fixed:
        def now(self) -> datetime:
            return NOW

    class Ids:
        def new_id(self, prefix: str) -> str:
            return prefix

    service = ApprovalService(store, Fixed(), Ids())  # type: ignore[arg-type]
    raised = call(
        "packets.request_send",
        {"approval_id": "apr_1", "fingerprint": "f", "packet": "p@1", "recipient": "counsel"},
        ToolOutcome.APPROVAL_REQUIRED,
    )
    await RejectedAttempts(MemoryArtifactStore(), service).cancel_approvals(
        make_ctx(), result_of(raised)
    )
    row = await store.get(ALICE, "apr_1")
    assert row is not None and row.status is ApprovalStatus.CANCELLED
    assert await store.list_pending(ALICE, None) == []


def row(source: CodeSource, attempts: int, outcome: str) -> CodeRow:
    return CodeRow("a", "p", "s@1", source, attempts, None, outcome)


def test_asking_and_limit_stopped_steps_are_not_first_attempt_successes() -> None:
    rows = [
        row(CodeSource.MODEL, 1, "ran"),
        row(CodeSource.MODEL, 2, "ran"),
        row(CodeSource.MODEL, 1, ASKED),
        row(CodeSource.MODEL, 1, LIMIT),
        row(CodeSource.FALLBACK, 3, "ran"),
    ]
    t = totals(rows)
    assert (t.skill_steps, t.first_try, t.after_feedback, t.fallbacks) == (5, 1, 1, 1)
    assert (t.asked, t.limited) == (1, 1)


def test_the_report_counts_asking_and_limit_steps_on_their_own() -> None:
    def step(sid: str, status: StepStatus, source: CodeSource | None, skill: str | None) -> Any:
        return StepRecord(
            step_id=sid, run_id="r", thread_id="t", user_id=ALICE, agent="a", phase="p",
            skill=skill, status=status, code_source=source, started_at=NOW,
        )  # fmt: skip

    rows = [
        step("s0", StepStatus.DONE, CodeSource.MODEL, "a@1"),
        step("s1", StepStatus.DONE, CodeSource.MODEL, "b@1"),
        step("s1-ask", StepStatus.WAITING, CodeSource.MODEL, None),  # b's question: not a step
        step("s2", StepStatus.PARTIAL, CodeSource.MODEL, "c@1"),
        step("s3", StepStatus.DONE, CodeSource.FALLBACK, "d@1"),
    ]
    c = step_counts(rows)
    assert (c.code_steps, c.model_steps, c.asking_steps, c.limit_steps, c.fallback_steps) == (
        4, 1, 1, 1, 1,
    )  # fmt: skip


# item 5: budgets


async def test_slow_attempts_end_at_the_steps_time_budget_and_the_script_runs() -> None:
    clock = iter([0.0, 0.0, 0.0, 100.0, 100.0, 100.0, 100.0])  # the second attempt is too late
    writer = StepCodeWriter(
        Writer([SAVER]), Spy([[CheckFailure("c", "d")]] * 3), manifest(), 90.0, lambda: next(clock)
    )
    wrote: list[tuple[str, Limits, int]] = []

    async def execute(code: str, allowed: Limits, attempt: Any) -> CodeRunResult:
        wrote.append((code, allowed, attempt.n))
        return result_of()

    async def note() -> str:
        return ""

    async def mark(n: int, failures: list[CheckFailure]) -> None:
        return None

    job = _job("Saves k.", [], [])
    job = type(job)(**{**job.__dict__, "skill": job.skill.model_copy(update={"script": "SCRIPT"})})
    done = await writer.run(job, execute, note, mark)
    assert done.source is CodeSource.FALLBACK and "90" in str(done.fallback_reason)
    assert [n for _, _, n in wrote] == [1, 4]  # one attempt, then the script


async def test_the_script_gets_the_whole_allowance_after_the_attempts_used_it() -> None:
    seen: list[int] = []

    class Burner(Writer):
        pass

    writer = StepCodeWriter(Writer([SAVER]), Spy([[CheckFailure("c", "d")]] * 3), manifest())

    async def execute(code: str, allowed: Limits, attempt: Any) -> CodeRunResult:
        seen.append(allowed.max_sdk_calls)
        used = [call("artifacts.save", {"artifact_id": "a", "version": 1})] * allowed.max_sdk_calls
        return result_of(*used) if attempt.n < 4 else result_of()

    async def note() -> str:
        return ""

    async def mark(n: int, failures: list[CheckFailure]) -> None:
        return None

    job = _job("Saves k.", [], [])
    job = type(job)(**{**job.__dict__, "limits": Limits(max_sdk_calls=6)})
    await writer.run(job, execute, note, mark)
    assert seen == [6, 0, 0, 6]  # attempts 2 and 3 had nothing left; the script had all of it


# item 7: each attempt is its own code run


async def test_the_same_code_in_two_attempts_keeps_both_rows() -> None:
    store = MemoryCodeRunStore()
    for n, source in ((1, CodeSource.MODEL), (4, CodeSource.FALLBACK)):
        await store.save(
            CodeRunRecord(
                code_hash="same",
                step_id="s",
                run_id="r",
                user_id=ALICE,
                code="c",
                status=CodeRunStatus.OK,
                created_at=NOW,
                source=source,
                attempt_n=n,
            )  # fmt: skip
        )
    assert len(await store.list_for_user(ALICE)) == 2
    latest = await store.get(ALICE, "s", "same")
    assert latest is not None and latest.source is CodeSource.FALLBACK


def test_attempts_are_this_step_runs_count_and_a_fallback_equal_to_the_script_is_its_own_row() -> (
    None
):
    def run(n: int, source: CodeSource, h: str, checks: list[str] | None = None) -> CodeRunRecord:
        return CodeRunRecord(
            code_hash=h, step_id="s", run_id="r", user_id=ALICE, code="c",
            status=CodeRunStatus.OK, created_at=NOW, source=source, attempt_n=n,
            failed_checks=checks or [],
        )  # fmt: skip

    step = StepRecord(
        step_id="s", run_id="r", thread_id="t", user_id=ALICE, agent="a", phase="p",
        skill="x@1", status=StepStatus.DONE, code_source=CodeSource.FALLBACK, code_hash="script",
        started_at=NOW,
    )  # fmt: skip
    runs = [
        run(1, CodeSource.MODEL, "m1", ["a: one"]),
        run(2, CodeSource.MODEL, "script", ["b: two"]),  # the model wrote the script's own text
        run(3, CodeSource.MODEL, "m3", ["c: three"]),
        run(4, CodeSource.FALLBACK, "script"),
        run(5, CodeSource.MODEL, "old", ["z: an older run of this step id"]),
    ]
    (got,) = code_rows([step], runs)
    assert got.attempts == 3 and got.last_failure == "c: three"


# the known limit of the subprocess sandbox (owner decision, REF28): documented, not fixed


@pytest.mark.xfail(
    strict=True,
    reason="Known limitation: the legacy static check only refuses direct calls, so a walk through "
    "an allowed module's attributes reaches sockets and files. It is not a security boundary; "
    "running model code in Docker is the first production step.",
)
def test_the_static_check_refuses_a_walk_through_an_allowed_module() -> None:
    from harness.adapters.subprocess_sandbox import check_code

    probe = (
        "import dataclasses\n"
        "m = dataclasses.sys.modules\n"
        "s = m['builtins'].__import__('socket').socket()\n"
    )
    with pytest.raises(SandboxViolation):
        check_code(probe, ["harness_sdk"])
