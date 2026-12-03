# LangGraph's builder generics are partly unknown to pyright strict; the boundaries we own
# (state, results, dependencies) stay fully typed.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportMissingTypeStubs=false
"""Fan-out of read-only checks with LangGraph `Send`, merged by id, saved by id."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from harness.core.subagents.briefs import MAX_CHECKS, split_briefs
from harness.core.subagents.models import (
    OUTCOME,
    DoneOutcome,
    FailedOutcome,
    MergedChecks,
    SkippedOutcome,
    SubtaskOutcome,
)
from harness.core.subagents.verify import ExcerptLookup, verify_claims
from harness.core.subagents.worker import SafeWorker, worker_context
from harness.domain.context import StepContext
from harness.domain.keys import stable_hash
from harness.domain.loop import SubagentBrief
from harness.domain.records import ArtifactRecord, SubtaskRecord
from harness.domain.results import HarnessEvent
from harness.domain.types import EventKind, StepStatus, VersionRef
from harness.ports import ArtifactStore, Clock, EventSink, SubtaskStore

ARTIFACT_KIND = "subagent_checks"


class _State(TypedDict):
    ctx: StepContext
    briefs: list[SubagentBrief]
    outcomes: Annotated[list[SubtaskOutcome], operator.add]


class _Job(TypedDict):
    ctx: StepContext
    brief: SubagentBrief


class GraphSubagentRunner:
    """Implements the loop's `SubagentRunner` port."""

    def __init__(
        self,
        worker: SafeWorker,
        excerpts: ExcerptLookup,
        subtasks: SubtaskStore,
        artifacts: ArtifactStore,
        events: EventSink,
        clock: Clock,
    ) -> None:
        self._worker = worker
        self._excerpts = excerpts
        self._subtasks = subtasks
        self._artifacts = artifacts
        self._events = events
        self._clock = clock
        graph: StateGraph[_State, None, _State, _State] = StateGraph(_State)
        graph.add_node("worker", self._work, input_schema=_Job)
        graph.add_conditional_edges(START, self._fan_out, ["worker"])
        graph.add_edge("worker", END)
        self._graph = graph.compile()

    async def run(self, ctx: StepContext, briefs: list[SubagentBrief]) -> list[VersionRef]:
        ordered, extra = split_briefs(briefs)
        state: Any = await self._graph.ainvoke(  # Any: graph state dict
            {"ctx": ctx, "briefs": ordered, "outcomes": []}
        )
        skipped = [
            SkippedOutcome(
                subtask_id=b.subtask_id, reason=f"more than {MAX_CHECKS} checks; did not run"
            )
            for b in extra
        ]
        outcomes: list[SubtaskOutcome] = [*state["outcomes"], *skipped]
        merged = MergedChecks(outcomes=sorted(outcomes, key=lambda o: o.subtask_id))
        return [await self._save(ctx, merged, [*ordered, *extra])]

    async def _fan_out(self, state: _State) -> list[Send]:
        # Each worker skips a subtask that is already saved as done (resume).
        return [Send("worker", _Job(ctx=state["ctx"], brief=b)) for b in state["briefs"]]

    async def _work(self, state: _Job) -> dict[str, list[SubtaskOutcome]]:
        ctx, brief = state["ctx"], state["brief"]
        saved = await self._subtasks.get(ctx.user_id, brief.subtask_id)
        if saved is not None and saved.status is StepStatus.DONE and saved.result is not None:
            return {"outcomes": [OUTCOME.validate_python(saved.result)]}
        await self._emit(ctx, EventKind.SUBAGENT_STARTED, brief.subtask_id)
        wctx = worker_context(ctx, brief)
        answer = await self._worker.run(wctx, brief)
        if isinstance(answer, str):
            outcome = FailedOutcome(subtask_id=brief.subtask_id, error=answer)
        else:
            claims = await verify_claims(ctx.user_id, answer, self._excerpts)
            outcome = DoneOutcome(
                subtask_id=brief.subtask_id, summary=answer.summary, claims=claims
            )
        now = self._clock.now()
        await self._subtasks.save(
            SubtaskRecord(
                subtask_id=brief.subtask_id,
                user_id=ctx.user_id,
                run_id=ctx.run_id,
                parent_step_id=ctx.step_id,
                brief=brief,
                status=StepStatus.DONE if isinstance(outcome, DoneOutcome) else StepStatus.FAILED,
                result=outcome.model_dump(mode="json"),
                created_at=now,
                updated_at=now,
            )
        )
        await self._emit(ctx, EventKind.SUBAGENT_FINISHED, brief.subtask_id)
        return {"outcomes": [outcome]}

    async def _save(
        self, ctx: StepContext, merged: MergedChecks, briefs: list[SubagentBrief]
    ) -> VersionRef:
        content = merged.model_dump_json()
        pairs = sorted({(r.id, r.version) for b in briefs for r in b.inputs})
        inputs = [VersionRef(id=i, version=v) for i, v in pairs]
        ident = f"checks-{stable_hash([o.subtask_id for o in merged.outcomes])[:16]}"
        existing = await self._artifacts.get(ctx.user_id, ident)
        version = 1 if existing is None else existing.version + 1
        if existing is not None and existing.content_hash == stable_hash(content):
            return VersionRef(id=ident, version=existing.version)
        await self._artifacts.save(
            ArtifactRecord(
                artifact_id=ident,
                version=version,
                kind=ARTIFACT_KIND,
                user_id=ctx.user_id,
                content=content,
                content_hash=stable_hash(content),
                inputs=[*inputs],
                created_at=self._clock.now(),
            )
        )
        return VersionRef(id=ident, version=version)

    async def _emit(self, ctx: StepContext, kind: EventKind, subtask_id: str) -> None:
        await self._events.emit(
            HarnessEvent(
                kind=kind,
                user_id=ctx.user_id,
                run_id=ctx.run_id,
                thread_id=ctx.thread_id,
                at=self._clock.now(),
                payload={"subtask_id": subtask_id, "parent_step_id": ctx.step_id},
            )
        )
