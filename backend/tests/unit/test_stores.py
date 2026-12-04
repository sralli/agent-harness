"""One contract for every store port, run against the memory fake and Postgres."""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import pytest
from tests.support import T0

from harness.adapters import memory as mem
from harness.adapters import postgres as pg
from harness.domain.errors import ApprovalMismatch, NotFound
from harness.domain.loop import SubagentBrief
from harness.domain.records import (
    ApprovalRecord,
    ArtifactRecord,
    CodeRunRecord,
    CollectionMember,
    CollectionVersionRecord,
    ExcerptRecord,
    FindingRecord,
    ModelCallRecord,
    RunRecord,
    SendRecord,
    SourceRecord,
    StepRecord,
    SubtaskRecord,
    ToolCallRecord,
)
from harness.domain.results import Limits
from harness.domain.types import (
    ApprovalStatus,
    ArtifactStatus,
    CodeRunStatus,
    FetchStatus,
    FindingKind,
    Known,
    RunStatus,
    SendStatus,
    StepStatus,
    ToolOutcome,
    Unknown,
    Unverified,
    VersionRef,
)

pytestmark = pytest.mark.asyncio


@dataclass
class Stores:
    runs: mem.MemoryRunStore | pg.PgRunStore
    steps: mem.MemoryStepStore | pg.PgStepStore
    code_runs: mem.MemoryCodeRunStore | pg.PgCodeRunStore
    tool_calls: mem.MemoryToolCallLog | pg.PgToolCallLog
    model_calls: mem.MemoryModelCallStore | pg.PgModelCallStore
    artifacts: mem.MemoryArtifactStore | pg.PgArtifactStore
    versions: mem.MemoryCollectionVersionStore | pg.PgCollectionVersionStore
    subtasks: mem.MemorySubtaskStore | pg.PgSubtaskStore
    approvals: mem.MemoryApprovalStore | pg.PgApprovalStore
    sends: mem.MemorySendLedger | pg.PgSendLedger
    evidence: mem.MemoryEvidenceStore | pg.PgEvidenceStore


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.db)])
def stores(request: pytest.FixtureRequest) -> Stores:
    if request.param == "memory":
        return Stores(
            mem.MemoryRunStore(),
            mem.MemoryStepStore(),
            mem.MemoryCodeRunStore(),
            mem.MemoryToolCallLog(),
            mem.MemoryModelCallStore(),
            mem.MemoryArtifactStore(),
            mem.MemoryCollectionVersionStore(),
            mem.MemorySubtaskStore(),
            mem.MemoryApprovalStore(),
            mem.MemorySendLedger(),
            mem.MemoryEvidenceStore(),
        )
    db = pg.Database(request.getfixturevalue("database_url"))
    return Stores(
        pg.PgRunStore(db),
        pg.PgStepStore(db),
        pg.PgCodeRunStore(db),
        pg.PgToolCallLog(db),
        pg.PgModelCallStore(db),
        pg.PgArtifactStore(db),
        pg.PgCollectionVersionStore(db),
        pg.PgSubtaskStore(db),
        pg.PgApprovalStore(db),
        pg.PgSendLedger(db),
        pg.PgEvidenceStore(db),
    )


def uid() -> str:
    return uuid.uuid4().hex[:10]


def step(user: UUID, run: str, step_id: str, status: StepStatus, **over: object) -> StepRecord:
    base: dict[str, object] = {
        "step_id": step_id,
        "run_id": run,
        "thread_id": "t",
        "user_id": user,
        "agent": "research",
        "phase": "p",
        "status": status,
        "started_at": T0,
    }
    return StepRecord.model_validate(base | over)


def artifact(user: UUID, aid: str, version: int = 1, **over: object) -> ArtifactRecord:
    base: dict[str, object] = {
        "artifact_id": aid,
        "version": version,
        "kind": "k",
        "user_id": user,
        "content": "c",
        "content_hash": "h",
        "created_at": T0,
    }
    return ArtifactRecord.model_validate(base | over)


def approval(user: UUID, aid: str, packet: str = "p") -> ApprovalRecord:
    return ApprovalRecord(
        approval_id=aid,
        user_id=user,
        run_id="r",
        thread_id="t",
        step_id="s",
        agent="patent",
        tool="packets.request_send",
        recipient="firm",
        packet_id=packet,
        packet_version=1,
        input_versions=[VersionRef(id="a", version=1)],
        action={"send": packet},
        fingerprint="fp",
        requested_at=T0,
    )


async def test_runs_round_trip_and_unfinished_list(stores: Stores) -> None:
    user, run = uuid.uuid4(), "run_" + uid()
    rec = RunRecord(
        run_id=run, thread_id="t", user_id=user, agent="a", status=RunStatus.RUNNING,
        created_at=T0, updated_at=T0,
    )  # fmt: skip
    await stores.runs.put(rec)
    await stores.runs.put(rec.model_copy(update={"status": RunStatus.DONE}))  # no-op
    assert (await stores.runs.get(user, run)) == rec
    assert run in {r.run_id for r in await stores.runs.list_unfinished()}
    await stores.runs.set_status(user, run, RunStatus.PAUSED, T0 + timedelta(seconds=1))
    got = await stores.runs.get(user, run)
    assert got and got.status is RunStatus.PAUSED
    assert run not in {r.run_id for r in await stores.runs.list_unfinished()}
    assert await stores.runs.get(uuid.uuid4(), run) is None
    with pytest.raises(NotFound):
        await stores.runs.set_status(user, "nope", RunStatus.DONE, T0)


async def test_step_history_is_append_only_and_latest_wins(stores: Stores) -> None:
    user, run = uuid.uuid4(), "run_" + uid()
    for sid in ("a", "b"):
        await stores.steps.append(step(user, run, run + sid, StepStatus.RUNNING))
    await stores.steps.append(step(user, run, run + "a", StepStatus.RUNNING))  # crash rerun
    last = await stores.steps.append(
        step(user, run, run + "a", StepStatus.DONE, finished_at=T0 + timedelta(seconds=2))
    )
    assert last.seq is not None
    latest = await stores.steps.list_for_run(user, run)
    assert [(s.step_id[-1], s.status) for s in latest] == [
        ("a", StepStatus.DONE),
        ("b", StepStatus.RUNNING),
    ]
    history = await stores.steps.history(user, run + "a")
    assert [s.status for s in history] == [StepStatus.RUNNING, StepStatus.RUNNING, StepStatus.DONE]
    assert [s.seq for s in history] == sorted(s.seq for s in history if s.seq is not None)
    assert await stores.steps.history(uuid.uuid4(), run + "a") == []


async def test_code_runs_replace_by_step_and_hash(stores: Stores) -> None:
    user, sid = uuid.uuid4(), "s_" + uid()
    rec = CodeRunRecord(
        code_hash="h", step_id=sid, run_id="r", user_id=user, code="x",
        status=CodeRunStatus.LIMIT_EXCEEDED, calls=[{"tool": "t"}], created_at=T0,
    )  # fmt: skip
    await stores.code_runs.save(rec)
    await stores.code_runs.save(rec.model_copy(update={"status": CodeRunStatus.OK}))
    got = await stores.code_runs.get(user, sid, "h")
    assert got and got.status is CodeRunStatus.OK and got.calls == [{"tool": "t"}]
    assert await stores.code_runs.get(uuid.uuid4(), sid, "h") is None


async def test_tool_and_model_logs_keep_the_first_record(stores: Stores) -> None:
    user, key = uuid.uuid4(), "k_" + uid()
    tool = ToolCallRecord(
        call_key=key, run_id="r", step_id="s", user_id=user, tool="t", args_hash="h",
        outcome=ToolOutcome.OK, result={"x": 1}, position=0, code_hash="c", created_at=T0,
    )  # fmt: skip
    await stores.tool_calls.put(tool)
    await stores.tool_calls.put(tool.model_copy(update={"outcome": ToolOutcome.FAILED}))
    got = await stores.tool_calls.get(user, key)
    assert got == tool
    assert [r.call_key for r in await stores.tool_calls.list_for_run(user, "r")] == [key]
    assert await stores.tool_calls.get(uuid.uuid4(), key) is None
    model = ModelCallRecord(
        call_key=key, run_id="r", step_id="s", attempt=1, user_id=user, purpose="route",
        inputs_hash="i", mode="fake", model="m", output={"agent": "x"}, created_at=T0,
    )  # fmt: skip
    await stores.model_calls.put(model)
    await stores.model_calls.put(model.model_copy(update={"output": {"agent": "y"}}))
    stored = await stores.model_calls.get(user, key)
    assert stored and stored.output == {"agent": "x"}
    quiet = await stores.model_calls.activity(user, "r", "other-step")
    assert (quiet.calls, quiet.last_at) == (0, None)
    later = model.model_copy(update={"call_key": key + "2", "created_at": T0 + timedelta(hours=1)})
    await stores.model_calls.put(later)
    busy = await stores.model_calls.activity(user, "r", "s")
    assert (busy.calls, busy.last_at) == (2, T0 + timedelta(hours=1))


async def test_artifacts_versions_dependents_and_staleness(stores: Stores) -> None:
    user, a, b = uuid.uuid4(), "a_" + uid(), "b_" + uid()
    ref = VersionRef(id=a, version=1)
    await stores.artifacts.save(artifact(user, a))
    await stores.artifacts.save(artifact(user, a, 2))
    await stores.artifacts.save(artifact(user, b, inputs=[ref]))
    await stores.artifacts.save(artifact(user, b, content="ignored second save"))
    latest = await stores.artifacts.get(user, a)
    assert latest and latest.version == 2
    kept = await stores.artifacts.get(user, b, 1)
    assert kept and kept.content == "c"
    assert [d.artifact_id for d in await stores.artifacts.dependents(user, ref)] == [b]
    await stores.artifacts.mark_stale(user, VersionRef(id=b, version=1), "input changed")
    stale = await stores.artifacts.get(user, b, 1)
    assert stale and stale.status is ArtifactStatus.STALE and stale.stale_reason == "input changed"
    with pytest.raises(NotFound):
        await stores.artifacts.mark_stale(user, VersionRef(id="nope", version=1), "x")
    assert await stores.artifacts.get(uuid.uuid4(), a) is None


async def test_collection_versions_are_shared_and_idempotent(stores: Stores) -> None:
    name = "c_" + uid()
    v1 = CollectionVersionRecord(
        collection=name, version=1, members=[CollectionMember(member_id="m", member_hash="x")],
        members_hash="h1", created_at=T0,
    )  # fmt: skip
    await stores.versions.put(v1)
    await stores.versions.put(v1.model_copy(update={"members_hash": "other"}))
    await stores.versions.put(v1.model_copy(update={"version": 2, "members_hash": "h2"}))
    latest = await stores.versions.latest(name)
    assert latest and latest.version == 2
    first = await stores.versions.latest(name + "x")
    assert first is None


async def test_subtasks_save_by_id(stores: Stores) -> None:
    user, sid = uuid.uuid4(), "sub_" + uid()
    brief = SubagentBrief(
        subtask_id=sid, objective="o", inputs=[], boundaries=[], acceptance=[],
        budget=Limits(), result_schema="SummarizeOut",
    )  # fmt: skip
    rec = SubtaskRecord(
        subtask_id=sid, user_id=user, run_id="r", parent_step_id="p", brief=brief,
        status=StepStatus.RUNNING, created_at=T0, updated_at=T0,
    )  # fmt: skip
    await stores.subtasks.save(rec)
    await stores.subtasks.save(
        rec.model_copy(update={"status": StepStatus.DONE, "result": {"t": 1}})
    )
    got = await stores.subtasks.get(user, sid)
    assert got and got.status is StepStatus.DONE and got.result == {"t": 1}
    assert len(await stores.subtasks.list_for_run(user, "r")) >= 1
    assert await stores.subtasks.get(uuid.uuid4(), sid) is None


async def test_approvals_decide_pending_and_cancel(stores: Stores) -> None:
    user, a1, a2 = uuid.uuid4(), "ap_" + uid(), "ap_" + uid()
    await stores.approvals.put(approval(user, a1, "pkt1"))
    await stores.approvals.put(approval(user, a2, "pkt2"))
    assert {r.approval_id for r in await stores.approvals.list_pending(user, None)} == {a1, a2}
    assert await stores.approvals.list_pending(user, "other-thread") == []
    with pytest.raises(ApprovalMismatch):
        await stores.approvals.decide(user, a1, "wrong", ApprovalStatus.APPROVED, "alice", T0, None)
    done = await stores.approvals.decide(
        user, a1, "fp", ApprovalStatus.APPROVED, "alice", T0, {"edited": True}
    )
    assert done.status is ApprovalStatus.APPROVED and done.edited_args == {"edited": True}
    assert done.decided_by == "alice"
    with pytest.raises(ApprovalMismatch):  # already decided
        await stores.approvals.decide(user, a1, "fp", ApprovalStatus.REJECTED, "alice", T0, None)
    with pytest.raises(NotFound):
        await stores.approvals.decide(user, "nope", "fp", ApprovalStatus.REJECTED, "a", T0, None)
    assert await stores.approvals.cancel_for_packet(user, "pkt2", 1) == [a2]
    cancelled = await stores.approvals.get(user, a2)
    assert cancelled and cancelled.status is ApprovalStatus.CANCELLED
    assert await stores.approvals.list_pending(user, None) == []


async def test_send_ledger_has_no_duplicates_and_settles(stores: Stores) -> None:
    user, key = uuid.uuid4(), "send_" + uid()
    rec = SendRecord(
        send_key=key, user_id=user, approval_id="a", packet_ref=VersionRef(id="p", version=2),
        status=SendStatus.INTENT, created_at=T0, updated_at=T0,
    )  # fmt: skip
    assert await stores.sends.record_intent(rec) is True
    assert await stores.sends.record_intent(rec) is False
    assert key in {r.send_key for r in await stores.sends.list_by_status(SendStatus.INTENT)}
    later = T0 + timedelta(seconds=5)
    await stores.sends.mark(user, key, SendStatus.UNKNOWN, None, later)
    got = await stores.sends.get(user, key)
    assert got and got.status is SendStatus.UNKNOWN and got.updated_at == later
    assert got.packet_ref == VersionRef(id="p", version=2)
    assert key not in {r.send_key for r in await stores.sends.list_by_status(SendStatus.INTENT)}
    with pytest.raises(NotFound):
        await stores.sends.mark(uuid.uuid4(), key, SendStatus.SENT, "d", later)


def source(user: UUID, sid: str, **over: object) -> SourceRecord:
    base: dict[str, object] = {
        "source_id": sid,
        "user_id": user,
        "url": "https://example.test/p",
        "content_hash": "h",
        "fetch_status": FetchStatus.OK,
        "fetched_at": Known(value=T0),
    }
    return SourceRecord.model_validate(base | over)


async def test_evidence_sources_round_trip_and_are_user_scoped(stores: Stores) -> None:
    alice, bob, sid = uuid.uuid4(), uuid.uuid4(), "src_" + uid()
    await stores.evidence.put_source(source(alice, sid))
    await stores.evidence.put_source(source(alice, sid, content_hash="other"))  # no-op
    got = await stores.evidence.get_source(alice, sid)
    assert got is not None and got.content_hash == "h" and got.fetched_at == Known(value=T0)
    assert await stores.evidence.get_source(bob, sid) is None
    assert [s.source_id for s in await stores.evidence.list_sources(alice)] == [sid]
    assert await stores.evidence.list_sources(bob) == []


async def test_evidence_failed_fetch_keeps_unverified_time(stores: Stores) -> None:
    user, sid = uuid.uuid4(), "src_" + uid()
    await stores.evidence.put_source(
        source(user, sid, fetch_status=FetchStatus.FAILED, fetched_at=Unverified())
    )
    got = await stores.evidence.get_source(user, sid)
    assert got is not None and got.fetched_at == Unverified()


async def test_evidence_excerpts_round_trip_and_are_user_scoped(stores: Stores) -> None:
    alice, bob, sid, eid = uuid.uuid4(), uuid.uuid4(), "src_" + uid(), "ex_" + uid()
    await stores.evidence.put_source(source(alice, sid))
    rec = ExcerptRecord(
        excerpt_id=eid, user_id=alice, source_id=sid, quote="q", locator="p1", units=Unknown()
    )
    await stores.evidence.put_excerpt(rec)
    await stores.evidence.put_excerpt(rec.model_copy(update={"quote": "changed"}))  # no-op
    assert await stores.evidence.get_excerpt(alice, eid) == rec
    assert await stores.evidence.get_excerpt(bob, eid) is None
    assert await stores.evidence.list_excerpts(alice, sid) == [rec]
    assert await stores.evidence.list_excerpts(bob, sid) == []


async def test_evidence_findings_round_trip_replace_and_are_user_scoped(stores: Stores) -> None:
    alice, bob, fid = uuid.uuid4(), uuid.uuid4(), "f_" + uid()
    rec = FindingRecord(finding_id=fid, user_id=alice, kind=FindingKind.FACT, statement="s")
    await stores.evidence.put_finding(rec)
    await stores.evidence.put_finding(rec.model_copy(update={"statement": "changed"}))  # no-op
    assert await stores.evidence.get_finding(alice, fid) == rec
    assert await stores.evidence.get_finding(bob, fid) is None
    linked = rec.model_copy(update={"conflicts_with": ["f_other"]})
    await stores.evidence.replace_finding(linked)
    assert await stores.evidence.list_findings(alice) == [linked]
    assert await stores.evidence.list_findings(bob) == []


async def test_evidence_same_source_id_is_stored_per_user(stores: Stores) -> None:
    alice, bob, sid = uuid.uuid4(), uuid.uuid4(), "src_" + uid()
    await stores.evidence.put_source(source(alice, sid, content_hash="alice-hash"))
    await stores.evidence.put_source(source(bob, sid, content_hash="bob-hash"))
    got_a, got_b = (
        await stores.evidence.get_source(alice, sid),
        await stores.evidence.get_source(bob, sid),
    )
    assert got_a is not None and got_a.content_hash == "alice-hash"
    assert got_b is not None and got_b.content_hash == "bob-hash"
    assert [s.content_hash for s in await stores.evidence.list_sources(bob)] == ["bob-hash"]


async def test_evidence_excerpt_saves_on_a_source_id_another_user_also_holds(
    stores: Stores,
) -> None:
    alice, bob, sid, eid = uuid.uuid4(), uuid.uuid4(), "src_" + uid(), "ex_" + uid()
    await stores.evidence.put_source(source(alice, sid))
    await stores.evidence.put_source(source(bob, sid))
    rec = ExcerptRecord(
        excerpt_id=eid, user_id=bob, source_id=sid, quote="q", locator="p1", units=Unknown()
    )
    await stores.evidence.put_excerpt(rec)
    assert await stores.evidence.get_excerpt(bob, eid) == rec
    assert await stores.evidence.list_excerpts(bob, sid) == [rec]
    assert await stores.evidence.list_excerpts(alice, sid) == []


async def test_replace_finding_does_not_overwrite_another_users_row(stores: Stores) -> None:
    alice, bob, fid = uuid.uuid4(), uuid.uuid4(), "f_" + uid()
    rec = FindingRecord(finding_id=fid, user_id=alice, kind=FindingKind.FACT, statement="mine")
    await stores.evidence.put_finding(rec)
    await stores.evidence.replace_finding(
        rec.model_copy(update={"user_id": bob, "statement": "hijacked"})
    )
    assert await stores.evidence.get_finding(alice, fid) == rec
    assert await stores.evidence.get_finding(bob, fid) is None
