"""Boot recovery for the chat app: what the app does before it takes a request.

It settles sends left in `intent` by asking the firm by key, removes sandbox leftovers and marks
runs that were mid-step when the process died. It does not look at the fixtures: the app's
fixtures change only when a person says `/changes`, and a recheck starts only when a person
says `/recheck` (decisions.md, D33).
"""

from __future__ import annotations

import logging

from harness.api.change_command import NoRecheck, StoredWork
from harness.core.changes import ChangeTracker, MemberImpacts
from harness.core.evidence.collection_versions import CollectionVersioner
from harness.core.recovery import BootRecovery
from harness.core.recovery.ports import OrphanCleaner
from harness.domain.errors import ToolFailure
from harness.domain.records import CollectionMember, RunRecord
from harness.ports import (
    AgentRegistry,
    ApprovalStore,
    ArtifactStore,
    Clock,
    CollectionVersionStore,
    DeliveryPort,
    EventSink,
    RunStore,
    SendLedger,
    StepStore,
)

log = logging.getLogger("harness.boot")


class NoFixtureCollections:
    """The app has no fixture files to watch at boot; a person applies changes in the chat."""

    def collections(self) -> dict[str, list[CollectionMember]]:
        return {}


class RunsStartAgain:
    """A run that died mid-step is not continued behind the person's back: it is marked failed
    with this reason, and the person asks again."""

    async def resume(self, run: RunRecord) -> None:
        raise ToolFailure(f"the process stopped during run {run.run_id}; ask again to rerun it")


def build_boot(
    agents: AgentRegistry,
    sandbox: OrphanCleaner,
    ledger: SendLedger,
    firm: DeliveryPort,
    versions: CollectionVersionStore,
    runs: RunStore,
    artifacts: ArtifactStore,
    steps: StepStore,
    approvals: ApprovalStore,
    events: EventSink,
    clock: Clock,
) -> BootRecovery:
    tracker = ChangeTracker(
        MemberImpacts({}), StoredWork(runs), artifacts, steps, approvals, events,
        NoRecheck(), clock,
    )  # fmt: skip
    return BootRecovery(
        agents, sandbox, ledger, firm, NoFixtureCollections(), versions,
        CollectionVersioner(versions, clock), tracker, runs, RunsStartAgain(), events, clock,
    )  # fmt: skip


async def recover(boot: BootRecovery) -> None:
    """Run the boot sequence once and say what it did."""
    report = await boot.run()
    log.info(
        "boot recovery: %d sends confirmed, %d unknown, %d runs marked failed",
        len(report.sends_sent),
        len(report.sends_unknown),
        len(report.runs_failed),
    )
