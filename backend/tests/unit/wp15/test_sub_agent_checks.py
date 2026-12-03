"""WP15 acceptance tests: parallel read-only checks, merged by id and verified."""

from __future__ import annotations

import asyncio
from uuid import UUID

from tests.support import ALICE, make_ctx

from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryEventSink,
    MemorySubtaskStore,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.stub_gateway import StubGateway
from harness.core.subagents import (
    CheckExecutor,
    ClaimStatus,
    DoneOutcome,
    FailedOutcome,
    GraphSubagentRunner,
    MergedChecks,
    SafeWorker,
    SkippedOutcome,
    normalise,
)
from harness.core.subagents.worker import worker_context
from harness.domain.context import StepContext
from harness.domain.loop import SubagentBrief
from harness.domain.results import Limits
from harness.domain.types import ToolOutcome, Unknown, VersionRef

EXCERPTS = {"ex1": "The sensor costs 40 USD per unit."}


class Excerpts:
    async def text(self, user_id: UUID, excerpt_id: str) -> str | None:
        return EXCERPTS.get(excerpt_id)


class Scripted:
    """Answers per objective; records the contexts it was given."""

    def __init__(self, answers: dict[str, object] | None = None) -> None:
        self.answers = answers or {}
        self.seen: list[StepContext] = []
        self.calls = 0

    async def execute(self, ctx: StepContext, brief: SubagentBrief) -> dict[str, object]:
        self.calls += 1
        self.seen.append(ctx)
        answer = self.answers.get(brief.objective, {"summary": f"ok {brief.objective}"})
        if isinstance(answer, Exception):
            raise answer
        assert isinstance(answer, dict)
        return answer  # pyright: ignore[reportUnknownVariableType]


def brief(name: str, refs: list[VersionRef] | None = None) -> SubagentBrief:
    return SubagentBrief(
        subtask_id="x",
        objective=name,
        inputs=refs or [],
        boundaries=["read-only"],
        acceptance=["one result"],
        budget=Limits(),
        result_schema="summarize",
    )


def build(
    executor: CheckExecutor,
    subtasks: MemorySubtaskStore | None = None,
    artifacts: MemoryArtifactStore | None = None,
) -> GraphSubagentRunner:
    return GraphSubagentRunner(
        SafeWorker(executor),
        Excerpts(),
        subtasks or MemorySubtaskStore(),
        artifacts or MemoryArtifactStore(),
        MemoryEventSink(),
        SystemClock(),
    )


async def merged(
    runner: GraphSubagentRunner, artifacts: MemoryArtifactStore, bs: list[SubagentBrief]
) -> MergedChecks:
    (ref,) = await runner.run(make_ctx(), bs)
    row = await artifacts.get(ALICE, ref.id, ref.version)
    assert row is not None
    return MergedChecks.model_validate_json(row.content)


async def test_same_inputs_give_the_same_ids_and_merged_output() -> None:
    names = ["a", "b", "c"]
    results: list[MergedChecks] = []
    for order in (names, list(reversed(names)), [*names, "a"]):  # reordered and duplicated
        art = MemoryArtifactStore()
        results.append(
            await merged(build(Scripted(), artifacts=art), art, [brief(n) for n in order])
        )
    assert results[0] == results[1] == results[2]
    ids = [o.subtask_id for o in results[0].outcomes]
    assert ids == sorted(ids) and len(ids) == 3


async def test_one_failing_worker_keeps_its_siblings_results() -> None:
    art = MemoryArtifactStore()
    ex = Scripted({"bad": RuntimeError("boom")})
    out = await merged(
        build(ex, artifacts=art), art, [brief("good1"), brief("bad"), brief("good2")]
    )
    status = sorted(o.status.value for o in out.outcomes)
    assert status == ["done", "done", "failed"]
    failed = [o for o in out.outcomes if isinstance(o, FailedOutcome)]
    assert len(failed) == 1 and "boom" in failed[0].error


async def test_a_worker_cannot_request_a_send_or_ask_the_user() -> None:
    art = MemoryArtifactStore()
    ex = Scripted(
        {
            "sender": {"summary": "s", "request_send": {"tool": "packets.request_send"}},
            "asker": {"summary": "s", "ask_user": {"question": "?"}},
            "fine": {"summary": "s"},
        }
    )
    out = await merged(
        build(ex, artifacts=art), art, [brief("sender"), brief("asker"), brief("fine")]
    )
    assert sorted(o.status.value for o in out.outcomes) == ["done", "failed", "failed"]
    assert ex.seen and all(c.read_only and c.parent_step_id == "r1-s0" for c in ex.seen)


async def test_claims_are_checked_against_their_excerpts() -> None:
    art = MemoryArtifactStore()
    claims = [
        {"text": "good", "excerpt_id": "ex1", "quote": "costs 40 USD"},
        {"text": "wrong quote", "excerpt_id": "ex1", "quote": "costs 90 USD"},
        {"text": "no excerpt"},
    ]
    ex = Scripted({"a": {"summary": "s", "claims": claims}})
    out = await merged(build(ex, artifacts=art), art, [brief("a")])
    (only,) = out.outcomes
    assert isinstance(only, DoneOutcome)
    got = [c.status for c in only.claims]
    assert only.claims[2].excerpt == Unknown(reason="no excerpt cited")
    assert got == [ClaimStatus.VERIFIED, ClaimStatus.UNVERIFIED, ClaimStatus.UNVERIFIED]


async def test_finished_subtasks_are_skipped_on_resume() -> None:
    subtasks, art = MemorySubtaskStore(), MemoryArtifactStore()
    first = Scripted()
    await build(first, subtasks, art).run(make_ctx(), [brief("a"), brief("b")])
    assert first.calls == 2
    second = Scripted()
    await build(second, subtasks, art).run(make_ctx(), [brief("a"), brief("b"), brief("c")])
    assert second.calls == 1


async def test_at_most_four_checks_run_in_parallel() -> None:
    barrier = asyncio.Barrier(4)

    class Parallel:
        async def execute(self, ctx: StepContext, brief: SubagentBrief) -> dict[str, object]:
            await asyncio.wait_for(barrier.wait(), 2)  # passes only if all four run together
            return {"summary": brief.objective}

    art = MemoryArtifactStore()
    out = await merged(build(Parallel(), artifacts=art), art, [brief(str(i)) for i in range(6)])
    done = [o for o in out.outcomes if isinstance(o, DoneOutcome)]
    skipped = [o for o in out.outcomes if isinstance(o, SkippedOutcome)]
    assert len(done) == 4 and len(skipped) == 2  # the extra two are recorded, not dropped
    assert all("did not run" in o.reason for o in skipped)
    assert len(normalise([brief(str(i)) for i in range(6)])) == 4


async def test_a_worker_context_is_refused_by_the_door_for_a_send_and_nothing_is_logged() -> None:
    log, artifacts, events = MemoryToolCallLog(), MemoryArtifactStore(), MemoryEventSink()
    door = StubGateway(artifacts, log, SystemClock(), events)
    parent = make_ctx(agent="patent")
    wctx = worker_context(parent, normalise([brief("a")])[0])
    assert wctx.read_only and wctx.subtask_id is not None
    for tool, args in (
        ("packets.request_send", {}),
        ("artifacts.save", {"kind": "k", "content": "c", "inputs": []}),
    ):
        result = await door.call(wctx, tool, args)
        assert result.outcome is ToolOutcome.DENIED
    assert await artifacts.list_for_user(ALICE) == []  # the save did not happen either
    assert {r.outcome for r in await log.list_for_run(ALICE, "r1")} == {ToolOutcome.DENIED}


async def test_the_merged_artifact_records_the_briefs_inputs_so_it_can_go_stale() -> None:
    art = MemoryArtifactStore()
    a, b = VersionRef(id="art_a", version=2), VersionRef(id="art_b", version=1)
    runner = build(Scripted(), artifacts=art)
    (ref,) = await runner.run(make_ctx(), [brief("x", [b, a]), brief("y", [a])])
    row = await art.get(ALICE, ref.id, ref.version)
    assert row is not None and row.inputs == [a, b]
    assert [r.artifact_id for r in await art.dependents(ALICE, a)] == [ref.id]
