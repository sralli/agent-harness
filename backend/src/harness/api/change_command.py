"""The chat command that applies the change files (CH-1, CH-2) and reopens what they touch.

The files are merged into the app's own working copy of the fixtures, then the change tracker
marks dependent outputs stale, cancels approvals on the old packet and blocks the steps that need
a person: the same tracker and the same impact table as `make demo`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

from pydantic import JsonValue

from harness.core.changes import ChangeTracker, ImpactedInput, MemberImpacts
from harness.core.changes.models import ChangeOutcome, CollectionDelta, MemberChange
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

COMMAND = re.compile(r"^\s*(/changes|apply (the )?(change files|changes))\b", re.IGNORECASE)
CHANGE_FILES = ("new_family_E.json", "new_contributor.json")


class ChangeFilesMissing(Exception):
    """The fixtures folder has no change files to apply."""


class ThreadIndex:
    """Whose work to look at: one user and the runs of the thread that asked."""

    def __init__(self, runs: RunStore, user_id: UUID, thread_id: str) -> None:
        self._runs, self._user, self._thread = runs, user_id, thread_id

    async def user_ids(self) -> list[UUID]:
        return [self._user]

    async def runs_for_user(self, user_id: UUID) -> list[RunRecord]:
        return await self._runs.list_for_thread(user_id, self._thread)


class NoRecheck:
    """The app does not rebuild on its own: a person asks for the recheck after reading this."""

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


def _read(path: Path) -> dict[str, JsonValue]:
    data: JsonValue = json.loads(path.read_text())
    assert isinstance(data, dict)
    return data


def _rows(data: dict[str, JsonValue], key: str) -> list[JsonValue]:
    rows = data.get(key)
    assert isinstance(rows, list)
    return rows


class ChangeCommand:
    def __init__(
        self,
        source: Path,
        working: Path,
        runs: RunStore,
        artifacts: ArtifactStore,
        steps: StepStore,
        approvals: ApprovalStore,
        sink: EventSink,
        clock: Clock,
    ) -> None:
        self._changes, self._working = source / "changes", working
        self._runs, self._artifacts, self._steps = runs, artifacts, steps
        self._approvals, self._sink, self._clock = approvals, sink, clock
        self._applied = False

    @staticmethod
    def matches(message: str) -> bool:
        return COMMAND.match(message) is not None

    async def apply(self, user_id: UUID, thread_id: str, run_id: str) -> str:
        """Merge the change files once, run the tracker, and say what it did."""
        if self._applied:
            await self._show_in_tracker(user_id, thread_id, run_id)
            return "The change files are already applied; nothing new to track."
        table = self._merge()
        self._applied = True
        tracker = ChangeTracker(
            MemberImpacts(table), ThreadIndex(self._runs, user_id, thread_id), self._artifacts,
            self._steps, self._approvals, IntoRun(self._sink, run_id), NoRecheck(), self._clock,
        )  # fmt: skip
        old, new = VersionRef(id="world", version=1), VersionRef(id="world", version=2)
        delta = CollectionDelta(
            collection="world", old=old, new=new,
            changes=[MemberChange(member_id=m, kind="added") for m in table],
        )  # fmt: skip
        summary = _summary(await tracker.apply(delta))
        await self._show_in_tracker(user_id, thread_id, run_id)
        return summary

    async def _show_in_tracker(self, user_id: UUID, thread_id: str, run_id: str) -> None:
        """Give the command its own run, holding the thread's steps as they are now, so the
        tracker (which follows the latest run) shows what went stale or blocked."""
        runs = await self._runs.list_for_thread(user_id, thread_id)
        if any(r.run_id == run_id for r in runs):
            return  # a card answered in an existing run: its steps already show the change
        now = self._clock.now()
        await self._runs.put(
            RunRecord(run_id=run_id, thread_id=thread_id, user_id=user_id, agent="changes",
                      status=RunStatus.DONE, created_at=now, updated_at=now)
        )  # fmt: skip
        for run in runs:
            for step in await self._steps.list_for_run(user_id, run.run_id):
                await self._steps.append(
                    step.model_copy(
                        update={
                            "run_id": run_id,
                            "step_id": f"{run_id}-{step.step_id}",
                            "seq": None,
                        }
                    )
                )

    def _merge(self) -> dict[str, list[ImpactedInput]]:
        if not all((self._changes / f).is_file() for f in CHANGE_FILES):
            raise ChangeFilesMissing(f"change files not found in {self._changes}")
        table: dict[str, list[ImpactedInput]] = {}
        pubs_path = self._working / "patents" / "publications.json"
        pubs = _read(pubs_path)
        ch1 = _read(self._changes / CHANGE_FILES[0])
        family, publications = ch1["family"], ch1["publications"]
        assert isinstance(family, dict) and isinstance(publications, list)
        _rows(pubs, "families").append(family)
        _rows(pubs, "publications").extend(publications)
        pubs_path.write_text(json.dumps(pubs, indent=2))
        relates = family["relates_to"]
        assert isinstance(relates, list)
        impacts = [
            ImpactedInput(
                input_id=str(inv), reason=f"{ch1['change_id']}: closer prior art to {inv}"
            )
            for inv in relates
        ]
        table[str(family["family_id"])] = impacts
        for pub in publications:
            assert isinstance(pub, dict)
            table[str(pub["publication_id"])] = impacts
        people_path = self._working / "people" / "contributors.json"
        people = _read(people_path)
        ch2 = _read(self._changes / CHANGE_FILES[1])
        person = ch2["contributor"]
        assert isinstance(person, dict) and isinstance(person["inventions"], list)
        _rows(people, "contributors").append(person)
        people_path.write_text(json.dumps(people, indent=2))
        table[str(person["person_id"])] = [
            ImpactedInput(
                input_id=str(inv),
                reason=f"outside contributor {person['person_id']} on {inv}; agreement unknown",
                counsel_question=(
                    f"Counsel: confirm {person['person_id']}'s contribution and ownership of {inv}"
                ),
            )
            for inv in person["inventions"]
        ]
        return table


def _names(refs: Sequence[VersionRef]) -> str:
    return ", ".join(str(r) for r in refs) or "none"


def _summary(outcome: ChangeOutcome) -> str:
    stale = [r for w in outcome.work for r in w.artifacts]
    blocked = [r for w in outcome.work for r in w.blocked]
    cancelled = [a for w in outcome.work for a in w.cancelled_approvals]
    if not stale:
        return "Applied change files CH-1 and CH-2. No saved work depends on them."
    return (
        "Applied change files CH-1 (closer prior art) and CH-2 (outside contributor). "
        f"Stale: {_names(stale)}. "
        f"Approvals cancelled: {', '.join(cancelled) or 'none'}. "
        f"Blocked until a person decides: {_names(blocked)}. "
        "Nothing is rebuilt until you ask for a recheck."
    )
