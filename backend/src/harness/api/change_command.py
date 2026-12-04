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
from typing import cast
from uuid import UUID

from harness.api.change_files import ChangeFiles
from harness.api.change_summary import ChangeSummary, CommandReply, counsel_sentence
from harness.core.changes import ChangeTracker, MemberImpacts
from harness.core.changes.models import ChangeOutcome, CollectionDelta, MemberChange
from harness.core.evidence.collection_versions import CollectionVersioner
from harness.domain.records import RunRecord
from harness.domain.results import HarnessEvent
from harness.domain.types import RunStatus, VersionRef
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
SUMMARY_EVENT = "change.summary"


class StoredWork:
    """Whose work to look at, read from the run store: every user that has runs."""

    def __init__(self, runs: RunStore) -> None:
        self._runs = runs

    async def user_ids(self) -> list[UUID]:
        return list(dict.fromkeys(r.user_id for r in await self._runs.list_all()))

    async def runs_for_user(self, user_id: UUID) -> list[RunRecord]:
        return [r for r in await self._runs.list_all() if r.user_id == user_id]


class NoRecheck:
    """The app marks and blocks. A person starts the recheck with /recheck (decisions.md, D33)."""

    async def start(
        self, user_id: UUID, thread_id: str, reason: str, stale: list[VersionRef]
    ) -> str:
        return f"recheck-{thread_id}"


class IntoRun:
    """Sends the asking user's tracker events to the run that is streaming now. Other users'
    events are not streamed to anyone: their marks are in the stores for their next load."""

    def __init__(self, sink: EventSink, user_id: UUID, run_id: str) -> None:
        self._sink, self._user, self._run_id = sink, user_id, run_id

    async def emit(self, event: HarnessEvent) -> None:
        if event.user_id == self._user:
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
        self._index = StoredWork(runs)
        self._summaries = ChangeSummary(artifacts, approvals)

    @staticmethod
    def matches(message: str) -> bool:
        return COMMAND.match(message) is not None

    async def restore(self) -> None:
        """After a restart, put the working fixtures back to the recorded version."""
        latest = await self._store.latest(COLLECTION)
        if latest is not None and latest.version >= 2:
            ChangeFiles(self._changes).merge(self._working)

    async def apply(self, user_id: UUID, thread_id: str, run_id: str) -> CommandReply:
        """Merge the change files once per collection version, run the tracker, say what it did."""
        await self._own_run(user_id, thread_id, run_id)
        files = ChangeFiles(self._changes)
        before = await self._versions.record(COLLECTION, files.members(self._working))
        files.merge(self._working)
        after = await self._versions.record(COLLECTION, files.members(self._working))
        if after.version == before.version:
            return CommandReply("The change files are already applied; nothing new to track.")
        table = files.impacts()
        tracker = ChangeTracker(
            MemberImpacts(table), self._index, self._artifacts, self._steps, self._approvals,
            IntoRun(self._sink, user_id, run_id), NoRecheck(), self._clock,
        )  # fmt: skip
        delta = CollectionDelta(
            collection=COLLECTION,
            old=VersionRef(id=COLLECTION, version=before.version),
            new=VersionRef(id=COLLECTION, version=after.version),
            changes=[MemberChange(member_id=m, kind="added") for m in table],
        )
        return await self._summary(user_id, files.headlines(), await tracker.apply(delta))

    async def _own_run(self, user_id: UUID, thread_id: str, run_id: str) -> None:
        """A run of its own, so the tracker can follow the thread; it holds no steps."""
        if await self._runs.get(user_id, run_id) is None:
            now = self._clock.now()
            await self._runs.put(
                RunRecord(run_id=run_id, thread_id=thread_id, user_id=user_id,
                          agent=CHANGES_AGENT, status=RunStatus.DONE, created_at=now,
                          updated_at=now)
            )  # fmt: skip

    async def _summary(
        self, user_id: UUID, headlines: list[tuple[str, str]], outcome: ChangeOutcome
    ) -> CommandReply:
        mine = next((w for w in outcome.work if w.user_id == user_id), None)  # never another's
        value = await self._summaries.build(user_id, headlines, mine)
        ids = " and ".join(i for i, _ in headlines)
        if mine is None:
            return CommandReply(
                f"Applied change files {ids}. No saved work depends on them.", SUMMARY_EVENT, value
            )
        questions = cast(list[str], value["counsel_questions"])
        text = (
            f"Applied change files {ids}. {len(mine.artifacts)} saved results are now out of date "
            f"and {len(mine.cancelled_approvals)} pending approvals were cancelled. "
            "Say /recheck when you want that work rerun."
        )
        if questions:
            text += " " + counsel_sentence(questions)
        return CommandReply(text, SUMMARY_EVENT, value)
