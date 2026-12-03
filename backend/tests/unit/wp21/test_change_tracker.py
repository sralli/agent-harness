"""WP21 acceptance tests: change tracker and restart recovery."""

from __future__ import annotations

import json
from datetime import datetime
from uuid import UUID

from tests.support import ALICE, BOB, T0, make_ctx

from harness.adapters.memory import (
    MemoryAgents,
    MemoryApprovalStore,
    MemoryArtifactStore,
    MemoryCollectionVersionStore,
    MemoryDelivery,
    MemoryEventSink,
    MemoryRunStore,
    MemorySendLedger,
    MemoryStepStore,
)
from harness.core.approvals import ApprovalService, SendOnce, SendState
from harness.core.changes import (
    ChangeTracker,
    ImpactedInput,
    MemberImpacts,
)
from harness.core.evidence.collection_versions import CollectionVersioner
from harness.core.evidence.versioning import ArtifactVersioner
from harness.core.recovery import BootRecovery
from harness.domain.records import (
    CollectionMember,
    RunRecord,
    SendRecord,
    StepRecord,
)
from harness.domain.results import DeliveryReceipt, DeliveryRequest
from harness.domain.types import (
    ArtifactStatus,
    RunStatus,
    SendStatus,
    StepStatus,
    VersionRef,
)


class Clock:
    def now(self) -> datetime:
        return T0


class Ids:
    def __init__(self) -> None:
        self.n = 0

    def new_id(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}_{self.n}"


class Index:
    def __init__(self, runs: MemoryRunStore, users: list[UUID], rows: list[RunRecord]) -> None:
        self._users = users
        self._rows = rows

    async def user_ids(self) -> list[UUID]:
        return self._users

    async def runs_for_user(self, user_id: UUID) -> list[RunRecord]:
        return [r for r in self._rows if r.user_id == user_id]


class Rechecks:
    def __init__(self) -> None:
        self.started: list[tuple[str, str]] = []

    async def start(
        self, user_id: UUID, thread_id: str, reason: str, stale: list[VersionRef]
    ) -> str:
        self.started.append((thread_id, reason))
        return f"recheck_{thread_id}"


class Sandbox:
    def __init__(self) -> None:
        self.containers = 2

    async def cleanup_orphans(self) -> int:
        n, self.containers = self.containers, 0
        return n


class Fixtures:
    def __init__(self, data: dict[str, list[CollectionMember]]) -> None:
        self.data = data

    def collections(self) -> dict[str, list[CollectionMember]]:
        return self.data


class Resumer:
    def __init__(self) -> None:
        self.resumed: list[str] = []

    async def resume(self, run: RunRecord) -> None:
        self.resumed.append(run.run_id)


def member(i: str, h: str = "h") -> CollectionMember:
    return CollectionMember(member_id=i, member_hash=h)


def run_row(
    run_id: str, thread: str, status: RunStatus = RunStatus.DONE, user: UUID = ALICE
) -> RunRecord:
    return RunRecord(
        run_id=run_id,
        thread_id=thread,
        user_id=user,
        agent="patent",
        status=status,
        created_at=T0,
        updated_at=T0,
    )


class World:
    """Two candidates. INV-1 has a comparison, forms, recommendation and packet; INV-4 and
    the research artifacts depend on other inputs."""

    def __init__(self) -> None:
        self.artifacts = MemoryArtifactStore()
        self.steps = MemoryStepStore()
        self.approvals = MemoryApprovalStore()
        self.events = MemoryEventSink()
        self.rechecks = Rechecks()
        self.runs = [run_row("r1", "t1"), run_row("r2", "t2")]
        self.versioner = ArtifactVersioner(self.artifacts, Clock())
        impacts = {
            "SYN-US-5100001": [
                ImpactedInput(input_id="INV-1", reason="SYN-US-5100001 is closer prior art")
            ],
            "P-5": [
                ImpactedInput(
                    input_id="INV-1",
                    reason="external contributor P-5, agreement Unknown",
                    counsel_question="Counsel: confirm P-5's contribution and ownership",
                )
            ],
        }
        self.tracker = ChangeTracker(
            MemberImpacts(impacts),
            Index(MemoryRunStore(), [ALICE, BOB], self.runs),
            self.artifacts,
            self.steps,
            self.approvals,
            self.events,
            self.rechecks,
            Clock(),
        )

    async def build(self) -> dict[str, VersionRef]:
        refs: dict[str, VersionRef] = {}
        chain = [
            ("cmp-INV-1", "INV-1", None),
            ("form-INV-1", None, "cmp-INV-1"),
            ("rec-INV-1", None, "form-INV-1"),
            ("pkt-INV-1", None, "rec-INV-1"),
            ("cmp-INV-4", "INV-4", None),
            ("research-matrix", "market", None),
        ]
        for aid, root, parent in chain:
            inputs = [VersionRef(id=root, version=1)] if root else [refs[parent or ""]]
            row = await self.versioner.save(ALICE, aid, "k", f"content {aid}", inputs)
            refs[aid] = VersionRef(id=aid, version=row.version)
        for run_id, thread, ids in (
            ("r1", "t1", ["cmp-INV-1", "form-INV-1", "rec-INV-1", "pkt-INV-1"]),
            ("r2", "t2", ["cmp-INV-4", "research-matrix"]),
        ):
            for aid in ids:
                await self.steps.append(
                    StepRecord(
                        step_id=f"{run_id}-{aid}",
                        run_id=run_id,
                        thread_id=thread,
                        user_id=ALICE,
                        agent="patent",
                        phase="work",
                        status=StepStatus.DONE,
                        outputs=[refs[aid]],
                        started_at=T0,
                        finished_at=T0,
                    )
                )
        return refs


async def test_closer_prior_art_marks_only_invention_one_work_stale() -> None:
    w = World()
    refs = await w.build()
    from harness.core.changes import diff_versions
    from harness.domain.records import CollectionVersionRecord

    old = CollectionVersionRecord(
        collection="patents", version=1, members=[member("A")], members_hash="a", created_at=T0
    )
    new = CollectionVersionRecord(
        collection="patents",
        version=2,
        members=[member("A"), member("SYN-US-5100001")],
        members_hash="b",
        created_at=T0,
    )
    pkt = refs["pkt-INV-1"]
    approval_svc = ApprovalService(w.approvals, Clock(), Ids())
    await approval_svc.request_send(
        make_ctx(agent="patent", run_id="r1", thread_id="t1"), "counsel", pkt, []
    )

    out = await w.tracker.apply(diff_versions(old, new))

    stale = {r.id for r in out.work[0].artifacts}
    assert stale == {"cmp-INV-1", "form-INV-1", "rec-INV-1", "pkt-INV-1"}
    for aid in ("cmp-INV-4", "research-matrix"):
        row = await w.artifacts.get(ALICE, aid)
        assert row is not None and row.status is ArtifactStatus.CURRENT
    assert len(out.work[0].cancelled_approvals) == 1
    assert not await w.approvals.list_pending(ALICE, "t1")
    assert list(out.work[0].rechecks) == ["t1"]  # nothing is rechecked for thread t2
    assert [t for t, _ in w.rechecks.started] == ["t1"]
    assert out.work == [out.work[0]] and all(x.user_id != BOB for x in out.work)
    latest = {s.step_id: s.status for s in await w.steps.list_for_run(ALICE, "r2")}
    assert set(latest.values()) == {StepStatus.DONE}


async def test_outside_contributor_raises_counsel_question_and_blocks_readiness() -> None:
    from harness.core.changes import diff_versions
    from harness.domain.records import CollectionVersionRecord

    w = World()
    refs = await w.build()
    old = CollectionVersionRecord(
        collection="people", version=1, members=[member("P-1")], members_hash="a", created_at=T0
    )
    new = CollectionVersionRecord(
        collection="people",
        version=2,
        members=[member("P-1"), member("P-5")],
        members_hash="b",
        created_at=T0,
    )
    before = await w.artifacts.get(ALICE, "pkt-INV-1")
    assert before is not None

    out = await w.tracker.apply(diff_versions(old, new))

    assert refs["pkt-INV-1"] in out.work[0].blocked
    questions = await w.artifacts.get(ALICE, "counsel-questions-INV-1")
    assert questions is not None
    assert "ownership" in json.loads(questions.content)["question"]
    steps = {s.step_id: s for s in await w.steps.list_for_run(ALICE, "r1")}
    assert steps["r1-pkt-INV-1"].status is StepStatus.BLOCKED
    assert "P-5" in (steps["r1-pkt-INV-1"].blocker or "")
    packet = await w.artifacts.get(ALICE, "pkt-INV-1")
    assert packet is not None and packet.status is ArtifactStatus.STALE
    # content is unchanged: the provenance change alone made it stale
    assert packet.content_hash == before.content_hash


class Crash(Exception):
    pass


class KillableFirm:
    def __init__(self) -> None:
        self.firm = MemoryDelivery()
        self.die_after_commit = False

    async def send(self, request: DeliveryRequest) -> DeliveryReceipt:
        receipt = await self.firm.send(request)
        if self.die_after_commit:
            raise Crash("killed after the firm committed")
        return receipt

    async def query(self, key: str) -> DeliveryReceipt | None:
        return await self.firm.query(key)


def boot(
    w: World,
    ledger: MemorySendLedger,
    firm: KillableFirm,
    runs: MemoryRunStore,
    resumer: Resumer,
    sandbox: Sandbox,
    fixtures: Fixtures,
) -> tuple[BootRecovery, MemoryCollectionVersionStore]:
    versions = MemoryCollectionVersionStore()
    rec = BootRecovery(
        MemoryAgents([]),
        sandbox,
        ledger,
        firm,
        fixtures,
        versions,
        CollectionVersioner(versions, Clock()),
        w.tracker,
        runs,
        resumer,
        w.events,
        Clock(),
    )
    return rec, versions


async def test_kill_during_send_and_form_write_then_restart_gives_one_effect_each() -> None:
    w = World()
    refs = await w.build()
    pkt = refs["pkt-INV-1"]
    ledger, firm = MemorySendLedger(), KillableFirm()
    ctx = make_ctx(agent="patent", run_id="r1", thread_id="t1")
    svc = ApprovalService(w.approvals, Clock(), Ids())
    req = await svc.request_send(ctx, "counsel", pkt, [])
    from harness.core.approvals import Decision

    await svc.decide(ALICE, req.approval_id, req.fingerprint, Decision.APPROVE)
    sender = SendOnce(w.approvals, w.artifacts, ledger, firm, Clock())

    firm.die_after_commit = True
    try:
        await sender.send(ALICE, req.approval_id)
        raise AssertionError("expected the kill")
    except Crash:
        pass
    # a form write killed before its step was recorded: the rerun writes the same content
    form_before = await w.artifacts.get(ALICE, "form-INV-1")
    assert form_before is not None

    runs = MemoryRunStore()
    await runs.put(run_row("r1", "t1", RunStatus.RUNNING))
    resumer, sandbox = Resumer(), Sandbox()
    rec, _ = boot(w, ledger, firm, runs, resumer, sandbox, Fixtures({}))
    report = await rec.run()

    assert report.sends_sent == [str(pkt)] and report.sends_unknown == []
    row = await ledger.get(ALICE, str(pkt))
    assert row is not None and row.status is SendStatus.SENT and row.delivery_id is not None
    assert resumer.resumed == ["r1"]
    again = await w.versioner.save(
        ALICE, "form-INV-1", "k", form_before.content, form_before.inputs
    )
    assert again.version == form_before.version  # no duplicate record
    firm.die_after_commit = False
    outcome = await sender.send(ALICE, req.approval_id)
    assert outcome.state is SendState.SENT and outcome.delivery_id == row.delivery_id
    assert len(firm.firm._receipts) == 1  # pyright: ignore[reportPrivateUsage]


async def test_send_the_firm_never_received_becomes_unknown_not_retried() -> None:
    w = World()
    ledger = MemorySendLedger()
    await ledger.record_intent(
        SendRecord(
            send_key="pkt@1",
            user_id=ALICE,
            approval_id="a1",
            packet_ref=VersionRef(id="pkt", version=1),
            status=SendStatus.INTENT,
            created_at=T0,
            updated_at=T0,
        )
    )
    firm = KillableFirm()
    rec, _ = boot(w, ledger, firm, MemoryRunStore(), Resumer(), Sandbox(), Fixtures({}))
    report = await rec.run()
    assert report.sends_unknown == ["pkt@1"]
    assert await firm.query("pkt@1") is None


async def test_leftover_sandbox_containers_are_removed_on_boot() -> None:
    w = World()
    sandbox = Sandbox()
    rec, _ = boot(
        w, MemorySendLedger(), KillableFirm(), MemoryRunStore(), Resumer(), sandbox, Fixtures({})
    )
    report = await rec.run()
    assert report.containers_removed == 2 and sandbox.containers == 0


async def test_boot_hashes_fixtures_and_a_new_member_reopens_affected_work() -> None:
    w = World()
    await w.build()
    fixtures = Fixtures({"patents": [member("A")]})
    runs = MemoryRunStore()
    await runs.put(run_row("rp", "tp", RunStatus.PAUSED))
    resumer = Resumer()
    rec, _ = boot(w, MemorySendLedger(), KillableFirm(), runs, resumer, Sandbox(), fixtures)
    first = await rec.run()
    assert first.collections_changed == []  # baseline
    fixtures.data = {"patents": [member("A"), member("SYN-US-5100001")]}
    second = await rec.run()
    assert second.collections_changed == ["patents"]
    assert [t for t, _ in w.rechecks.started] == ["t1"]
    third = await rec.run()
    assert third.collections_changed == []  # same hash: no second recheck
    assert len(w.rechecks.started) == 1
    assert resumer.resumed == []  # the paused run stays paused
    row = await runs.get(ALICE, "rp")
    assert row is not None and row.status is RunStatus.PAUSED


async def test_a_run_that_cannot_resume_is_marked_failed_and_reported() -> None:
    class Broken:
        async def resume(self, run: RunRecord) -> None:
            raise RuntimeError("no checkpoint")

    w = World()
    runs = MemoryRunStore()
    await runs.put(run_row("r9", "t9", RunStatus.RUNNING))
    rec, _ = boot(w, MemorySendLedger(), KillableFirm(), runs, Resumer(), Sandbox(), Fixtures({}))
    rec._resumer = Broken()  # pyright: ignore[reportPrivateUsage]
    report = await rec.run()
    assert "r9" in report.runs_failed
    row = await runs.get(ALICE, "r9")
    assert row is not None and row.status is RunStatus.FAILED
