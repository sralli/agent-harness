"""Boot sequence (architecture section 9). Run it before the API accepts requests."""

from __future__ import annotations

from uuid import UUID

from pydantic import Field

from harness.core.changes import ChangeTracker, diff_versions
from harness.core.evidence.collection_versions import CollectionVersioner
from harness.core.recovery.ports import FixtureCollections, OrphanCleaner, RunResumer
from harness.domain.records import RunRecord
from harness.domain.results import HarnessEvent
from harness.domain.types import EventKind, Frozen, RunStatus, SendStatus, StepStatus
from harness.ports import (
    AgentRegistry,
    Clock,
    CollectionVersionStore,
    DeliveryPort,
    EventSink,
    RunStore,
    SendLedger,
    StepStore,
)


class BootReport(Frozen):
    containers_removed: int = 0
    sends_sent: list[str] = Field(default_factory=lambda: [])
    sends_unknown: list[str] = Field(default_factory=lambda: [])
    collections_changed: list[str] = Field(default_factory=lambda: [])
    runs_resumed: list[str] = Field(default_factory=lambda: [])
    runs_failed: dict[str, str] = Field(default_factory=lambda: {})  # run_id -> why
    rechecks_failed: dict[str, str] = Field(default_factory=lambda: {})  # thread_id -> why


class BootRecovery:
    def __init__(
        self,
        agents: AgentRegistry,
        sandbox: OrphanCleaner,
        ledger: SendLedger,
        firm: DeliveryPort,
        fixtures: FixtureCollections,
        versions: CollectionVersionStore,
        versioner: CollectionVersioner,
        tracker: ChangeTracker,
        runs: RunStore,
        resumer: RunResumer,
        events: EventSink,
        clock: Clock,
        steps: StepStore | None = None,
    ) -> None:
        self._agents = agents
        self._sandbox = sandbox
        self._ledger = ledger
        self._firm = firm
        self._fixtures = fixtures
        self._versions = versions
        self._versioner = versioner
        self._tracker = tracker
        self._runs = runs
        self._resumer = resumer
        self._events = events
        self._clock = clock
        self._steps = steps

    async def run(self) -> BootReport:
        self._agents.reload()  # 1. agents and skills
        removed = await self._sandbox.cleanup_orphans()  # 2
        sent, unknown = await self._settle_sends()  # 3
        changed, recheck_failed = await self._apply_fixture_changes()  # 4
        resumed, failed = await self._resume_runs()  # 5; 6. paused runs are not touched
        return BootReport(
            containers_removed=removed,
            sends_sent=sent,
            sends_unknown=unknown,
            collections_changed=changed,
            runs_resumed=resumed,
            runs_failed=failed,
            rechecks_failed=recheck_failed,
        )

    async def _settle_sends(self) -> tuple[list[str], list[str]]:
        """Ask the firm by key. Found: sent. Not found: unknown, shown to the person, never
        retried blindly."""
        sent: list[str] = []
        unknown: list[str] = []
        for row in await self._ledger.list_by_status(SendStatus.INTENT):
            receipt = await self._firm.query(row.send_key)
            now = self._clock.now()
            if receipt is None:
                await self._ledger.mark(row.user_id, row.send_key, SendStatus.UNKNOWN, None, now)
                unknown.append(row.send_key)
            else:
                await self._ledger.mark(
                    row.user_id, row.send_key, SendStatus.SENT, receipt.delivery_id, now
                )
                sent.append(row.send_key)
        return sent, unknown

    async def _apply_fixture_changes(self) -> tuple[list[str], dict[str, str]]:
        changed: list[str] = []
        failed: dict[str, str] = {}
        for name, members in sorted(self._fixtures.collections().items()):
            before = await self._versions.latest(name)
            after = await self._versioner.record(name, members)
            if before is None or after.version == before.version:
                continue  # first sight is the baseline; unchanged needs nothing
            outcome = await self._tracker.apply(diff_versions(before, after))
            changed.append(name)
            for item in outcome.work:
                failed.update(item.recheck_failures)
        return changed, failed

    async def _resume_runs(self) -> tuple[list[str], dict[str, str]]:
        resumed: list[str] = []
        failed: dict[str, str] = {}
        for run in await self._runs.list_unfinished():
            await self._runs.set_status(
                run.user_id, run.run_id, RunStatus.CRASHED, self._clock.now()
            )
            await self._announce(run.run_id, run.thread_id, run.user_id, EventKind.RECOVERY_STARTED)
            try:
                await self._resumer.resume(run)
            except Exception as err:  # reported in the report and the run's status, not hidden
                await self._runs.set_status(
                    run.user_id, run.run_id, RunStatus.FAILED, self._clock.now()
                )
                failed[run.run_id] = f"{type(err).__name__}: {err}"
                await self._close_steps(run)
                continue
            resumed.append(run.run_id)
            await self._announce(
                run.run_id, run.thread_id, run.user_id, EventKind.RECOVERY_FINISHED
            )
        return resumed, failed

    async def _close_steps(self, run: RunRecord) -> None:
        """A failed run leaves no step open: its running and waiting steps end as failed."""
        if self._steps is None:
            return
        open_states = (StepStatus.RUNNING, StepStatus.WAITING)
        for step in await self._steps.list_for_run(run.user_id, run.run_id):
            if step.status in open_states:
                await self._steps.append(
                    step.model_copy(
                        update={
                            "status": StepStatus.FAILED,
                            "blocker": "process restarted",
                            "finished_at": self._clock.now(),
                            "seq": None,
                        }
                    )
                )

    async def _announce(self, run_id: str, thread_id: str, user_id: UUID, kind: EventKind) -> None:
        await self._events.emit(
            HarnessEvent(
                kind=kind, user_id=user_id, run_id=run_id, thread_id=thread_id, at=self._clock.now()
            )
        )
