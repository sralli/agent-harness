"""Boot recovery for the chat app: what the app does before it takes a request.

It settles sends left in `intent` by asking the firm by key, removes sandbox leftovers and marks
runs that were mid-step when the process died. It does not look at the fixtures: the app's
fixtures change only when a person says `/changes`, and a recheck starts only when a person
says `/recheck` (decisions.md, D33).
"""

from __future__ import annotations

import logging
from typing import Any

import psycopg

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

BOOT_LOCK_KEY = 7_302_017  # arbitrary; one number for "this app's boot recovery"


class BootLock:
    """A Postgres advisory lock held on its own connection for as long as the process lives.

    The app runs as one process. Boot recovery treats every send in `intent` and every running
    run in the database as left over from a dead process, so a second process that booted while
    the first still served would corrupt live work. The process that gets the lock recovers; any
    other skips recovery. Without a database URL there is nothing shared, so it is always free.
    """

    def __init__(self, database_url: str | None) -> None:
        self._url = database_url
        self._conn: psycopg.AsyncConnection[Any] | None = None  # Any: psycopg row type

    async def acquire(self) -> bool:
        if self._url is None:
            return True
        conn = await psycopg.AsyncConnection.connect(self._url, autocommit=True)
        cur = await conn.execute("SELECT pg_try_advisory_lock(%s)", (BOOT_LOCK_KEY,))
        row = await cur.fetchone()
        if row is None or not row[0]:
            await conn.close()
            return False
        self._conn = conn
        return True

    async def release(self) -> None:
        if self._conn is not None:
            await self._conn.close()  # closing the session frees its advisory locks
            self._conn = None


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
        steps,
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
