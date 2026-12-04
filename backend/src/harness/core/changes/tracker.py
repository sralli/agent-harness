"""Reopen only the work a change touches: mark it stale, cancel its approvals, recheck."""

from __future__ import annotations

import json
from uuid import UUID

from harness.core.changes.impact import ImpactResolver
from harness.core.changes.models import (
    ChangeOutcome,
    CollectionDelta,
    ImpactedInput,
    StaleWork,
)
from harness.core.changes.ports import RecheckStarter, WorkIndex
from harness.core.evidence.versioning import ArtifactVersioner
from harness.domain.keys import stable_hash
from harness.domain.records import RunRecord, StepRecord
from harness.domain.results import HarnessEvent
from harness.domain.types import ArtifactStatus, EventKind, StepStatus, VersionRef
from harness.ports import (
    ApprovalStore,
    ArtifactStore,
    Clock,
    EventSink,
    StepStore,
)

QUESTIONS_KIND = "counsel-questions"
DOCUMENT_KIND = "document"  # written by harness.api.documents
# A run report records what a run found when it ran. A later change does not make it stale: the
# next run saves a new version of it, and its `inputs` still show what it was made from.
SNAPSHOT_KINDS = frozenset({"run-report"})


def questions_id(user_id: UUID, input_id: str) -> str:
    """Per user: artifact ids are unique across all users, so a shared id would let only the
    first user who applies a change get the question."""
    return f"{QUESTIONS_KIND}-{input_id}-{stable_hash([str(user_id)])[:8]}"


class ChangeTracker:
    def __init__(
        self,
        resolver: ImpactResolver,
        index: WorkIndex,
        artifacts: ArtifactStore,
        steps: StepStore,
        approvals: ApprovalStore,
        events: EventSink,
        recheck: RecheckStarter,
        clock: Clock,
    ) -> None:
        self._resolver = resolver
        self._index = index
        self._artifacts = artifacts
        self._steps = steps
        self._approvals = approvals
        self._events = events
        self._recheck = recheck
        self._clock = clock
        self._versioner = ArtifactVersioner(artifacts, clock)

    async def apply(self, delta: CollectionDelta) -> ChangeOutcome:
        impacts = self._resolver.impacts(delta)
        work: list[StaleWork] = []
        if impacts:
            for user_id in await self._index.user_ids():
                item = await self._apply_for_user(user_id, impacts)
                if item is not None:
                    work.append(item)
        return ChangeOutcome(delta=delta, work=work)

    async def _apply_for_user(
        self, user_id: UUID, impacts: list[ImpactedInput]
    ) -> StaleWork | None:
        by_input: dict[str, list[ImpactedInput]] = {}
        for impact in impacts:
            by_input.setdefault(impact.input_id, []).append(impact)
        rows = await self._artifacts.list_for_user(user_id)
        # ref -> (reason, blocked). Direct dependents first, then everything built on them.
        marked: dict[VersionRef, tuple[str, bool]] = {}
        queue: list[VersionRef] = []
        for row in rows:
            hits = [i for ref in row.inputs for i in by_input.get(ref.id, [])]
            if hits and row.status is ArtifactStatus.CURRENT:
                ref = VersionRef(id=row.artifact_id, version=row.version)
                marked[ref] = (_reason(hits), any(h.counsel_question for h in hits))
                queue.append(ref)
        while queue:
            ref = queue.pop(0)
            reason, blocked = marked[ref]
            for dep in await self._artifacts.dependents(user_id, ref):
                dref = VersionRef(id=dep.artifact_id, version=dep.version)
                if (
                    dep.status is ArtifactStatus.CURRENT
                    and dep.kind not in SNAPSHOT_KINDS
                    and dref not in marked
                ):
                    marked[dref] = (f"{reason} (via {ref})", blocked)
                    queue.append(dref)
        if not marked:
            return None
        for ref, (reason, _) in marked.items():
            await self._artifacts.mark_stale(user_id, ref, reason)
        cancelled: list[str] = []
        for ref in marked:
            cancelled += await self._approvals.cancel_for_packet(user_id, ref.id, ref.version)
        await self._save_questions(user_id, impacts)
        rechecks, failures = await self._reopen_steps(user_id, marked)
        return StaleWork(
            user_id=user_id,
            artifacts=list(marked),
            blocked=[r for r, (_, b) in marked.items() if b],
            cancelled_approvals=cancelled,
            rechecks=rechecks,
            recheck_failures=failures,
        )

    async def _save_questions(self, user_id: UUID, impacts: list[ImpactedInput]) -> None:
        for impact in impacts:
            if impact.counsel_question is None:
                continue
            body = json.dumps(
                {"subject": impact.input_id, "question": impact.counsel_question}, sort_keys=True
            )
            await self._versioner.save(
                user_id, questions_id(user_id, impact.input_id), QUESTIONS_KIND, body
            )

    async def _reopen_steps(
        self, user_id: UUID, marked: dict[VersionRef, tuple[str, bool]]
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Append a stale (or blocked) event to each step that made or used stale work, then
        start one recheck run per affected thread."""
        threads: dict[str, list[VersionRef]] = {}
        reasons: dict[str, str] = {}
        latest: dict[str, RunRecord] = {}
        runs: list[RunRecord] = await self._index.runs_for_user(user_id)
        for run in runs:
            for step in await self._steps.list_for_run(user_id, run.run_id):
                touched = [r for r in [*step.outputs, *step.input_versions] if r in marked]
                if not touched:
                    continue
                reason, blocked = marked[touched[0]]
                await self._append_event(step, reason, blocked)
                await self._emit(run, touched, marked)
                threads.setdefault(run.thread_id, []).extend(touched)
                reasons.setdefault(run.thread_id, reason)
                latest[run.thread_id] = run
        await self._emit_documents(user_id, marked, threads, latest)
        started: dict[str, str] = {}
        failures: dict[str, str] = {}
        for thread_id, refs in threads.items():
            unique = list(dict.fromkeys(refs))
            try:
                started[thread_id] = await self._recheck.start(
                    user_id, thread_id, reasons[thread_id], unique
                )
            except Exception as err:  # one thread failing must not stop the others; it is reported
                failures[thread_id] = f"{type(err).__name__}: {err}"
        return started, failures

    async def _emit_documents(
        self,
        user_id: UUID,
        marked: dict[VersionRef, tuple[str, bool]],
        threads: dict[str, list[VersionRef]],
        latest: dict[str, RunRecord],
    ) -> None:
        """A document is no step's output, so no step event says it went stale. It is told to
        each thread whose steps made what the document was built from."""
        for ref in marked:
            row = await self._artifacts.get(user_id, ref.id, ref.version)
            if row is None or row.kind != DOCUMENT_KIND:
                continue
            built_from = {str(i) for i in row.inputs if isinstance(i, VersionRef)}
            for thread_id, touched in threads.items():
                if built_from & {str(t) for t in touched}:
                    await self._emit(latest[thread_id], [ref], marked)

    async def _append_event(self, step: StepRecord, reason: str, blocked: bool) -> None:
        now = self._clock.now()
        await self._steps.append(
            step.model_copy(
                update={
                    "status": StepStatus.BLOCKED if blocked else StepStatus.STALE,
                    "blocker": reason,
                    "started_at": now,
                    "finished_at": now,
                    "seq": None,
                }
            )
        )

    async def _emit(
        self, run: RunRecord, refs: list[VersionRef], marked: dict[VersionRef, tuple[str, bool]]
    ) -> None:
        """One event per stale artifact, so the tracker can show each one's reason."""
        for ref in refs:
            await self._events.emit(
                HarnessEvent(
                    kind=EventKind.ARTIFACT_STALE,
                    user_id=run.user_id,
                    run_id=run.run_id,
                    thread_id=run.thread_id,
                    at=self._clock.now(),
                    payload={
                        "artifact_id": ref.id,
                        "version": ref.version,
                        "reason": marked[ref][0],
                        "artifacts": [str(r) for r in refs],
                    },
                )
            )


def _reason(hits: list[ImpactedInput]) -> str:
    return "; ".join(dict.fromkeys(h.reason for h in hits))
