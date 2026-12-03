"""The chat command that applies the change files (CH-1, CH-2) and reopens what they touch.

The files are merged into the app's working copy of the fixtures and recorded as a new version
of the watched collection (so a repeat is a no-op, also after a restart). The change tracker then
marks dependent outputs stale, cancels approvals on the old packet and blocks the steps that need
a person: the same tracker and impact table as `make demo`, over every user and thread this
process has served.
"""

from __future__ import annotations

import re
from pathlib import Path
from uuid import UUID

from harness.api.change_files import ChangeFiles
from harness.core.changes import ChangeTracker, MemberImpacts
from harness.core.changes.models import ChangeOutcome, CollectionDelta, MemberChange
from harness.core.evidence.collection_versions import CollectionVersioner
from harness.domain.records import RunRecord
from harness.domain.results import HarnessEvent
from harness.domain.types import EntityRef, RunStatus, VersionRef
from harness.ports import (
    ApprovalStore,
    ArtifactStore,
    Clock,
    EventSink,
    RunStore,
    StepStore,
)
from harness.ports.stores import CollectionVersionStore

COMMAND = re.compile(r"^\s*(/changes|apply (the )?(change files|changes))\b", re.IGNORECASE)
CHANGES_AGENT = "changes"  # the agent name on the run that carries a change command
COLLECTION = "world"


class SeenWork:
    """Whose work to look at: every user and thread this process has served."""

    def __init__(self, runs: RunStore) -> None:
        self._runs = runs
        self._threads: dict[UUID, set[str]] = {}

    def note(self, user_id: UUID, thread_id: str) -> None:
        self._threads.setdefault(user_id, set()).add(thread_id)

    async def user_ids(self) -> list[UUID]:
        return list(self._threads)

    async def runs_for_user(self, user_id: UUID) -> list[RunRecord]:
        out: list[RunRecord] = []
        for thread in sorted(self._threads.get(user_id, set())):
            out += await self._runs.list_for_thread(user_id, thread)
        return out


class NoRecheck:
    """The app marks and blocks; it does not rebuild on its own (README, Limitations)."""

    async def start(
        self, user_id: UUID, thread_id: str, reason: str, stale: list[VersionRef]
    ) -> str:
        return f"recheck-{thread_id}"


class IntoRun:
    """Sends the tracker's events to the run that is streaming now."""

    def __init__(self, sink: EventSink, run_id: str) -> None:
        self._sink, self._run_id = sink, run_id

    async def emit(self, event: HarnessEvent) -> None:
        await self._sink.emit(event.model_copy(update={"run_id": self._run_id}))


class ChangeCommand:
    def __init__(
        self,
        source: Path,
        working: Path,
        versions: CollectionVersionStore,
        runs: RunStore,
        artifacts: ArtifactStore,
        steps: StepStore,
        approvals: ApprovalStore,
        sink: EventSink,
        clock: Clock,
    ) -> None:
        self._changes, self._working = source / "changes", working
        self._versions = CollectionVersioner(versions, clock)
        self._store = versions
        self._runs, self._artifacts, self._steps = runs, artifacts, steps
        self._approvals, self._sink, self._clock = approvals, sink, clock
        self._seen = SeenWork(runs)

    @staticmethod
    def matches(message: str) -> bool:
        return COMMAND.match(message) is not None

    def note(self, user_id: UUID, thread_id: str) -> None:
        self._seen.note(user_id, thread_id)

    async def restore(self) -> None:
        """After a restart, put the working fixtures back to the recorded version."""
        latest = await self._store.latest(COLLECTION)
        if latest is not None and latest.version >= 2:
            ChangeFiles(self._changes).merge(self._working)

    async def apply(self, user_id: UUID, thread_id: str, run_id: str) -> str:
        """Merge the change files once per collection version, run the tracker, say what it did."""
        self.note(user_id, thread_id)
        await self._own_run(user_id, thread_id, run_id)
        files = ChangeFiles(self._changes)
        before = await self._versions.record(COLLECTION, files.members(self._working))
        files.merge(self._working)
        after = await self._versions.record(COLLECTION, files.members(self._working))
        if after.version == before.version:
            return "The change files are already applied; nothing new to track."
        table = files.impacts()
        tracker = ChangeTracker(
            MemberImpacts(table), self._seen, self._artifacts, self._steps, self._approvals,
            IntoRun(self._sink, run_id), NoRecheck(), self._clock,
        )  # fmt: skip
        delta = CollectionDelta(
            collection=COLLECTION,
            old=VersionRef(id=COLLECTION, version=before.version),
            new=VersionRef(id=COLLECTION, version=after.version),
            changes=[MemberChange(member_id=m, kind="added") for m in table],
        )
        return await self._summary(await tracker.apply(delta))

    async def _own_run(self, user_id: UUID, thread_id: str, run_id: str) -> None:
        """A run of its own, so the tracker can follow the thread; it holds no steps."""
        if await self._runs.get(user_id, run_id) is None:
            now = self._clock.now()
            await self._runs.put(
                RunRecord(run_id=run_id, thread_id=thread_id, user_id=user_id,
                          agent=CHANGES_AGENT, status=RunStatus.DONE, created_at=now,
                          updated_at=now)
            )  # fmt: skip

    async def _name(self, user_id: UUID, ref: VersionRef) -> str:
        """`kind (INV-1)` rather than a bare id, so a person can tell what must be redone."""
        row = await self._artifacts.get(user_id, ref.id, ref.version)
        if row is None:
            return str(ref)
        inventions = sorted({i.id for i in row.inputs if isinstance(i, EntityRef)})
        return f"{row.kind} ({', '.join(inventions)})" if inventions else row.kind

    async def _summary(self, outcome: ChangeOutcome) -> str:
        if not outcome.work:
            return "Applied change files CH-1 and CH-2. No saved work depends on them."
        stale: list[str] = []
        blocked: list[str] = []
        cancelled: list[str] = []
        for work in outcome.work:
            stale += [await self._name(work.user_id, r) for r in work.artifacts]
            blocked += [await self._name(work.user_id, r) for r in work.blocked]
            cancelled += work.cancelled_approvals
        return (
            "Applied change files CH-1 (closer prior art) and CH-2 (outside contributor). "
            f"Stale, to run again: {', '.join(stale)}. "
            f"Approvals cancelled: {', '.join(cancelled) or 'none'}. "
            f"Blocked until a person decides: {', '.join(blocked) or 'none'}. "
            "The app marks and blocks; it does not rebuild by itself yet."
        )
