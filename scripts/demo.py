"""The whole story in one command: `make demo` (fake model) and `make record` (live Claude).

Run from `backend/` with `PYTHONPATH=src:.`; the Makefile does that.

    python ../scripts/demo.py                  fake model, offline, nothing to configure
    python ../scripts/demo.py --live PATH      live Claude; ANTHROPIC_API_KEY from the environment
                                               only; writes the recording to PATH

The story: both agents run through the parent loop, the Patent agent asks to send a packet,
the first request is rejected (nothing sent), the second is approved and sent once, the change
files are added to the fixtures, the process restarts, and boot recovery prints what became
stale, cancelled and blocked. The same story runs against any `ModelPort`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO
from uuid import UUID

from harness.adapters.memory import (
    MemoryApprovalStore,
    MemoryArtifactStore,
    MemoryCodeRunStore,
    MemoryCollectionVersionStore,
    MemoryDelivery,
    MemoryEventSink,
    MemoryEvidenceStore,
    MemoryModelCallStore,
    MemoryRunStore,
    MemorySendLedger,
    MemoryStepStore,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.models import ClaudeModel, RecordingModel, RecordingStore
from harness.adapters.models.claude import (
    HAIKU,
    SONNET,
    ClientFactory,
    anthropic_client_factory,
)
from harness.adapters.models.fake_rules import register_fake_rules
from harness.adapters.plugins.agents import YamlAgentRegistry
from harness.adapters.plugins.skills import PluginSkills
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools.registry import build_toolbox
from harness.api.code_summary import CodeRow, code_rows, render
from harness.api.legal_boundary import LegalBoundary
from harness.core.approvals import (
    ApprovalService,
    Decision,
    SendApprovalRaiser,
    SendOnce,
    SendState,
)
from harness.core.approvals.fingerprint import send_key
from harness.core.changes import ChangeTracker, ImpactedInput, MemberImpacts
from harness.core.evidence.collection_versions import CollectionVersioner
from harness.core.gateway import (
    CallBudget,
    Gateway,
    backend_handlers,
    with_artifact_events,
)
from harness.core.loop import (
    LoopDeps,
    LoopResult,
    ModuleGates,
    ParentLoop,
)
from harness.core.loop.input_summary import input_artifacts
from harness.core.loop.step_checks import ContractChecker
from harness.core.loop.thread_outputs import ThreadOutputs
from harness.core.loop.tool_turns import ToolTurnRunner
from harness.core.models import FakeEngine, ModelSwitch, RuleRegistry
from harness.core.recovery import BootRecovery
from harness.core.router import Router
from harness.core.skills import SkillResolver
from harness.domain.context import StepContext
from harness.domain.errors import UnsafeRecording
from harness.domain.records import (
    ApprovalRecord,
    ArtifactRecord,
    CollectionMember,
    RunRecord,
    StepRecord,
)
from harness.domain.results import Limits
from harness.domain.types import (
    ArtifactStatus,
    CodeRunStatus,
    ExecutionMode,
    StepStatus,
    ToolOutcome,
    VersionRef,
)
from harness.ports import ModelPort
from langgraph.checkpoint.memory import InMemorySaver

BACKEND = Path(__file__).resolve().parents[1] / "backend"
USER = UUID("00000000-0000-4000-8000-0000000000d1")
RESEARCH_ASK = "Research who already solves room occupancy sensing and what customers say is missing."
PATENT_ASK = "Review our patent disclosures: which inventions deserve counsel review?"
SELECTED = ["INV-1", "INV-4"]
SDK = ["harness_sdk"]
SKILL_TOOLS = (
    "docs.list",
    "docs.read",
    "patents.search",
    "patents.fetch",
    "patents.family",
    "evidence.excerpt",
    "artifacts.save",
    "artifacts.get",
    "forms.fill",
    "forms.validate",
    "packets.build",
    "packets.request_send",
)
SKILL_LIMITS = Limits(max_sdk_calls=80, wall_seconds=30, cpu_seconds=20)
LOOP_SDK_CALLS = (
    200  # the shipped agents allow 60 per run; the demo allows the full story
)
Json = dict[str, Any]  # Any: JSON


class Ids:
    def __init__(self) -> None:
        self._n = 0

    def new_id(self, prefix: str) -> str:
        self._n += 1
        return f"{prefix}_{self._n}"


class DirCollections:
    """The fixture collections the tracker watches: patents and people, hashed per member."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def collections(self) -> dict[str, list[CollectionMember]]:
        """One collection, so one boot sees every change together."""
        return {
            "world": self._members("patents/publications.json", "families", "family_id")
            + self._members("people/contributors.json", "contributors", "person_id")
        }

    def _members(self, path: str, key: str, ident: str) -> list[CollectionMember]:
        rows: list[Json] = json.loads((self._root / path).read_text())[key]
        out: list[CollectionMember] = []
        for row in rows:
            digest = json.dumps(row, sort_keys=True)
            out.append(CollectionMember(member_id=row[ident], member_hash=digest))
            out += [
                CollectionMember(member_id=m, member_hash=digest)
                for m in row.get("members", [])
            ]
        return out


@dataclass(frozen=True)
class StoryResult:
    """What the story left in the stores; tests assert on this, never on the printed text."""

    stale: list[VersionRef]
    stale_kinds: list[str]  # artifact kinds the lineage reached, sorted, no repeats
    by_invention: dict[
        str, list[str]
    ]  # invention id -> "kind:status" of every artifact listing it
    cancelled: list[str]
    blocked: list[str]
    untouched: list[VersionRef]
    deliveries: dict[str, str]  # packet -> delivery id
    new_packet: VersionRef
    old_send: SendState
    agents: list[str]
    research_status: str
    patent_status: str


class NoResume:
    async def resume(self, run: RunRecord) -> None:
        raise RuntimeError(f"run {run.run_id} cannot continue in this demo")


class Index:
    """Whose work to look at: the demo has one user and the threads it started."""

    def __init__(self, runs: MemoryRunStore, threads: list[str]) -> None:
        self._runs, self._threads = runs, threads

    async def user_ids(self) -> list[UUID]:
        return [USER]

    async def runs_for_user(self, user_id: UUID) -> list[RunRecord]:
        out: list[RunRecord] = []
        for t in self._threads:
            out += await self._runs.list_for_thread(user_id, t)
        return out


class World:
    """Everything that survives a restart: the stores, the fixtures folder and the firm."""

    def __init__(
        self, workdir: Path, out: TextIO, mode: ExecutionMode = ExecutionMode.CODE
    ) -> None:
        self.out = out
        self.mode = mode
        self.seconds: dict[str, float] = {}  # wall-clock per story section
        self.processes: list[
            Process
        ] = []  # every process the story started, oldest first
        self.fixtures = workdir / "fixtures"
        shutil.copytree(BACKEND / "fixtures", self.fixtures)
        shutil.rmtree(self.fixtures / "changes")  # applied later, by hand
        self.agents_dir = workdir / "agents"
        shutil.copytree(BACKEND / "agents", self.agents_dir)
        for manifest in self.agents_dir.glob("*/agent.yaml"):
            manifest.write_text(
                manifest.read_text().replace(
                    "max_sdk_calls: 60", f"max_sdk_calls: {LOOP_SDK_CALLS}"
                )
            )
        self.clock = SystemClock()
        self.ids = Ids()
        self.artifacts = MemoryArtifactStore()
        self.steps = MemoryStepStore()
        self.runs = MemoryRunStore()
        self.approvals = MemoryApprovalStore()
        self.ledger = MemorySendLedger()
        self.firm = MemoryDelivery()
        self.versions = MemoryCollectionVersionStore()
        self.events = MemoryEventSink()
        self.model_calls = MemoryModelCallStore()
        self.threads: list[str] = []
        self.packets: dict[str, VersionRef] = {}  # candidate -> its packet
        self.recheck_log: list[str] = []
        self.approval_ids: list[str] = []

    @contextmanager
    def timed(self, section: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.seconds[section] = time.perf_counter() - start

    def say(self, text: str = "") -> None:
        print(text, file=self.out)


class Process:
    """What a restart throws away and rebuilds: tool door, sandbox, loop, services."""

    def __init__(self, world: World, model: ModelPort) -> None:
        w = world
        self.world = w
        self.model = model
        w.processes.append(self)
        self.approvals = ApprovalService(w.approvals, w.clock, w.ids)
        self.sender = SendOnce(w.approvals, w.artifacts, w.ledger, w.firm, w.clock)
        self.code_runs = MemoryCodeRunStore()
        self.tool_log = MemoryToolCallLog()
        self.registry = YamlAgentRegistry(w.agents_dir, BACKEND / "skills")
        evidence = MemoryEvidenceStore()
        door = self.door = Gateway(
            with_artifact_events(
                backend_handlers(build_toolbox(w.fixtures, w.artifacts, w.clock)),
                w.events,
                w.clock,
            ),
            self.tool_log,
            CallBudget(1000),
            evidence,
            w.clock,
            approvals=SendApprovalRaiser(self.approvals, w.artifacts),
            agents=self.registry,
        )
        self.sandbox = SubprocessSandbox(door)
        self.skills = PluginSkills(BACKEND / "skills", self.registry)
        deps = LoopDeps(
            model=model,
            sandbox=self.sandbox,
            resolver=SkillResolver(self.registry, self.skills),
            steps=w.steps,
            code_runs=self.code_runs,
            artifacts=w.artifacts,
            events=w.events,
            clock=w.clock,
            gates=ModuleGates(w.agents_dir),
            mode=w.mode,
            checker=ContractChecker(
                w.artifacts,
                evidence,
                LegalBoundary(BACKEND / "skills"),
                ThreadOutputs(w.runs, w.steps),
            ),
            tools=door,
            model_calls=w.model_calls,
        )
        self.loop = ParentLoop(
            deps,
            self.registry,
            Router(model, self.registry),
            w.runs,
            InMemorySaver(),
            w.clock,
        )

    async def request_handoff(
        self, built: Json, recipient: str, run_id: str, candidate: str = "INV-1"
    ) -> ApprovalRecord:
        """Run request-handoff: the tool door creates the approval; return the pending one."""
        await self.skill(
            "request-handoff",
            {"packets": built["packets"], "recipient": recipient},
            run_id,
        )
        ref = self.world.packets[candidate]
        for row in await self.world.approvals.list_pending(USER, "t-patent"):
            if row.recipient == recipient and row.packet_id == ref.id:
                return row
        rows = await self.tool_log.list_for_run(USER, run_id)
        log = "; ".join(f"{r.tool} {r.outcome.value} {r.args_summary}" for r in rows)
        raise RuntimeError(
            f"the door raised no approval for {recipient}; tool calls of run {run_id}: "
            f"{log or 'none'}"
        )

    async def skill(
        self, name: str, params: Json | None = None, run_id: str = "prep"
    ) -> Json:
        """Run one skill's script in the sandbox, as the loop does, and return its result."""
        scripts = BACKEND / "skills" / name / "scripts"
        code = f"PARAMS = {params or {}!r}\n" + (scripts / "run.py").read_text()
        ctx = StepContext(
            user_id=USER,
            run_id=run_id,
            thread_id="t-patent",
            step_id=f"{run_id}-{name}",
            agent="patent",
            phase="prepare",
        )
        if (
            self.world.mode is ExecutionMode.TOOLS
        ):  # same skill, one tool call per model turn
            turns = ToolTurnRunner(self.model, self.door)
            skill = self.skills.load(name)
            rows = await self.world.artifacts.list_for_user(USER)
            refs = [
                f"{r.artifact_id}@{r.version}"
                for r in rows
                if r.status.value == "current"
            ]
            request = {
                "input_artifacts": await input_artifacts(
                    self.world.artifacts, USER, refs
                )
            }
            # tool mode makes one model call per tool call: the agent's tool-mode budget
            budget = self.registry.get("patent").limits_for(True)
            out = await turns.run(
                ctx, code, SDK, budget, SKILL_TOOLS, skill, params, request
            )
        else:
            out = await self.sandbox.run(
                ctx, code, SDK, SKILL_LIMITS, SKILL_TOOLS, scripts
            )
        if out.status is not CodeRunStatus.OK or out.result is None:
            raise RuntimeError(f"skill {name} ended {out.status.value}: {out.error}")
        result: Json = json.loads(out.result)
        return result

    async def prepare(self, selected: list[str], run_id: str) -> Json:
        """Selection, forms, field checks and counsel packets for the chosen candidates."""
        w = self.world
        filled = await self.skill(
            "fill-disclosure-forms", {"selected": selected}, run_id
        )
        forms = {f["candidate"]: f["form_ids"] for f in filled["forms"]}
        await self.skill("validate-fields", {"forms": forms}, run_id)
        # claim chart and recommendation: skills record their own inputs (lineage)
        await self.skill("feature-matrix", None, run_id)
        await self.skill("recommend-next-action", None, run_id)
        built = await self.skill("build-counsel-packet", {"selected": selected}, run_id)
        for p in built["packets"]:
            ref = VersionRef(id=p["packet_id"], version=p["version"])
            w.packets[p["candidate"]] = ref
            await w.steps.append(
                StepRecord(
                    step_id=f"{run_id}-packet-{p['candidate']}",
                    run_id="patent-run",
                    thread_id="t-patent",
                    user_id=USER,
                    agent="patent",
                    phase="packet",
                    mode=w.mode,
                    status=StepStatus.DONE,
                    outputs=[ref],
                    started_at=w.clock.now(),
                    finished_at=w.clock.now(),
                )
            )
        return built


def build_model(world: World) -> ModelPort:
    """The fake model: deterministic rules behind the same switch the live model uses."""
    registry = RuleRegistry()
    register_fake_rules(registry)
    return ModelSwitch(
        FakeEngine(registry), world.model_calls, world.clock, "fake", lambda _p: "fake"
    )


def describe(result: LoopResult) -> str:
    extra = f" ({result.reason.splitlines()[0][:90]})" if result.reason else ""
    return f"{result.status}{extra}; {len(result.refs)} saved artifacts"


async def run_agents(p: Process) -> dict[str, str]:
    w = p.world
    statuses: dict[str, str] = {}
    stopped: dict[str, str] = {}
    w.say("== 1. Two agents, one runtime")
    for agent, thread, run, ask in (
        ("research", "t-research", "research-run", RESEARCH_ASK),
        ("patent", "t-patent", "patent-run", PATENT_ASK),
    ):
        w.threads.append(thread)
        result = await p.loop.start(USER, thread, run, ask)
        statuses[agent] = result.status
        w.say(f"[{agent}] routed to '{result.agent}': {describe(result)}")
        last = {s.phase: s.status.value for s in await w.steps.list_for_run(USER, run)}
        w.say("    phases: " + ", ".join(f"{k}={v}" for k, v in last.items()))
        stopped[agent] = next(reversed(last), "none")
    w.say(
        "Research runs every phase, voice of customer included, and saves its outputs."
    )
    where = stopped.get("patent", "none")
    note = ": only a person may choose the candidates" if where == "select" else ""
    w.say(f"The Patent agent stopped at '{where}'{note}.")
    return statuses


async def approve_and_send(p: Process) -> None:
    w = p.world
    w.say("\n== 2. Selection, packets, approval (reject once, approve v1, send once)")
    built = await p.prepare(SELECTED, "prep")
    for pk in built["packets"]:
        w.say(
            f"selected {pk['candidate']}: packet {pk['packet_id']} v{pk['version']} ({pk['readiness']})"
        )
    packet = w.packets["INV-1"]
    first = await p.request_handoff(built, "counsel", "ask1")
    w.approval_ids.append(first.approval_id)
    w.say(
        f"the tool door raised approval {first.approval_id} for {packet}: {first.action}"
    )
    await p.approvals.decide(
        USER, first.approval_id, first.fingerprint, Decision.REJECT
    )
    w.say(f"person REJECTED it -> sent: {await w.firm.query(str(packet)) is not None}")
    again = await p.request_handoff(built, "counsel", "ask2")
    w.approval_ids.append(again.approval_id)
    await p.approvals.decide(
        USER, again.approval_id, again.fingerprint, Decision.APPROVE
    )
    w.say(f"person APPROVED v{packet.version} ({again.approval_id})")
    # a second recipient is asked for and left unanswered: the change below must cancel it
    pending = await p.request_handoff(built, "second-counsel", "ask3")
    w.approval_ids.append(pending.approval_id)
    w.say(f"also pending, unanswered: {pending.approval_id} -> second-counsel")
    one = await p.sender.send(USER, again.approval_id)
    two = await p.sender.send(USER, again.approval_id)
    w.say(
        f"send #1: {one.state.value} {one.delivery_id}; send #2: {two.state.value} {two.delivery_id}"
    )
    w.say(
        f"send-once: one delivery for the packet: {one.delivery_id == two.delivery_id}"
    )
    w.say(
        f"INV-4 is a draft (readiness {built['packets'][1]['readiness']}): request-handoff makes no request for it"
    )


def add_change_files(w: World) -> dict[str, list[ImpactedInput]]:
    """Merge the two change files into the live fixtures; return which inventions each new
    member touches. Which artifacts depend on an invention is not listed here: skills recorded
    that as lineage (`inputs`) when they saved, and the tracker follows it."""
    w.say("\n== 3. Change files arrive")
    table: dict[str, list[ImpactedInput]] = {}
    changes = BACKEND / "fixtures" / "changes"
    pubs_path = w.fixtures / "patents" / "publications.json"
    pubs: Json = json.loads(pubs_path.read_text())
    ch1: Json = json.loads((changes / "new_family_E.json").read_text())
    pubs["families"].append(ch1["family"])
    pubs["publications"].extend(ch1["publications"])
    pubs_path.write_text(json.dumps(pubs, indent=2))
    for pub in ch1["publications"]:
        table[pub["publication_id"]] = [
            ImpactedInput(
                input_id=inv,
                reason=f"{pub['publication_id']} is closer prior art to {inv}",
            )
            for inv in ch1["family"]["relates_to"]
        ]
    table[ch1["family"]["family_id"]] = table[ch1["publications"][0]["publication_id"]]
    people_path = w.fixtures / "people" / "contributors.json"
    people: Json = json.loads(people_path.read_text())
    ch2: Json = json.loads((changes / "new_contributor.json").read_text())
    person = ch2["contributor"]
    people["contributors"].append(person)
    people_path.write_text(json.dumps(people, indent=2))
    table[person["person_id"]] = [
        ImpactedInput(
            input_id=inv,
            reason=f"outside contributor {person['person_id']} on {inv}; agreement unknown",
            counsel_question=f"Counsel: confirm {person['person_id']}'s contribution and ownership of {inv}",
        )
        for inv in person["inventions"]
    ]
    w.say(f"added {ch1['change_id']}: {ch1['description']}")
    w.say(f"added {ch2['change_id']}: {ch2['description']}")
    return table


class Rechecker:
    """Reopened work: the tracker asks for a recheck; the demo runs it once boot is finished."""

    def __init__(self) -> None:
        self.queued: list[tuple[str, str, list[VersionRef]]] = []

    async def start(
        self, user_id: UUID, thread_id: str, reason: str, stale: list[VersionRef]
    ) -> str:
        self.queued.append((thread_id, reason, stale))
        return f"recheck-{thread_id}"

    async def run(self, p: Process) -> None:
        for thread_id, reason, stale in self.queued:
            w = p.world
            candidates = [c for c, ref in w.packets.items() if ref in stale]
            await p.prepare(candidates, f"recheck-{thread_id}")
            w.recheck_log.append(
                f"recheck-{thread_id}: rebuilt {', '.join(candidates)}; reason: {reason}"
            )


async def restart_and_recover(
    w: World, model: ModelPort, table: Mapping[str, list[ImpactedInput]]
) -> Process:
    w.say("\n== 4. Restart: a new process over the same stores")
    p = Process(w, model)
    rechecker = Rechecker()
    tracker = ChangeTracker(
        MemberImpacts(dict(table)), Index(w.runs, w.threads), w.artifacts, w.steps,
        w.approvals, w.events, rechecker, w.clock,
    )  # fmt: skip
    versions = CollectionVersioner(w.versions, w.clock)
    boot = BootRecovery(
        p.registry, p.sandbox, w.ledger, w.firm, DirCollections(w.fixtures), w.versions,
        versions, tracker, w.runs, NoResume(), w.events, w.clock,
    )  # fmt: skip
    report = await boot.run()
    w.say(
        f"boot: collections changed {report.collections_changed}; runs resumed {report.runs_resumed}"
    )
    await rechecker.run(p)
    return p


async def show_consequences(w: World, old: dict[str, VersionRef]) -> None:
    w.say("\n== 5. What the change did")
    rows = await w.artifacts.list_for_user(USER)
    stale = [r for r in rows if r.status is ArtifactStatus.STALE]
    w.say("STALE:")
    for r in stale:
        w.say(f"  {r.kind} {r.artifact_id} v{r.version}: {r.stale_reason}")
    rows_a = [
        a for i in w.approval_ids if (a := await w.approvals.get(USER, i)) is not None
    ]
    cancelled = [a for a in rows_a if a.status.value == "cancelled"]
    w.say("CANCELLED approvals:")
    for a in cancelled:
        w.say(
            f"  {a.approval_id} ({a.action['tool']} -> {a.recipient}) for {a.packet_id} v{a.packet_version}"
        )
    w.say("BLOCKED steps (a person must decide):")
    for s in await w.steps.list_for_run(USER, "patent-run"):
        if s.status is StepStatus.BLOCKED:
            w.say(f"  {s.step_id}: {s.blocker}")
    for r in rows:
        if r.kind == "counsel-questions":
            w.say(f"  question for counsel: {json.loads(r.content)['question']}")
            break
    untouched = [r for r in rows if r.artifact_id == old["INV-4"].id]
    w.say("lineage marked stale: " + ", ".join(sorted({r.kind for r in stale})))
    w.say(
        "UNTOUCHED: "
        + ", ".join(f"{r.artifact_id} v{r.version} {r.status.value}" for r in untouched)
    )
    w.say("v2 after the recheck:")
    for r in w.recheck_log:
        w.say(f"  {r}")
    now = await w.artifacts.get(USER, old["INV-1"].id)
    assert now is not None
    w.say(
        f"  INV-1 packet is now v{now.version} ({now.status.value}); the v1 approval is void and "
        "a new send waits until counsel answers the open question (D33a)"
    )


async def story(
    model_for: Callable[[World], ModelPort],
    out: TextIO,
    mode: ExecutionMode = ExecutionMode.CODE,
    observe: Callable[[World, StoryResult], Awaitable[None]] | None = None,
) -> StoryResult:
    """The whole story. `observe` sees the world (stores, processes) and the result before the world is removed."""
    workdir = Path(tempfile.mkdtemp(prefix="harness-demo-"))
    w = World(workdir, out, mode)
    try:
        model = model_for(w)
        p = Process(w, model)
        await BootRecoveryBaseline(w, p).run()
        with w.timed("1 agents"):
            statuses = await run_agents(p)
        with w.timed("2 selection, approval, send"):
            await approve_and_send(p)
        old = dict(w.packets)
        table = add_change_files(w)
        with w.timed("3 change, restart, recheck"):
            p2 = await restart_and_recover(w, model, table)
            await show_consequences(w, old)
        ctx = StepContext(
            user_id=USER,
            run_id="patent-run",
            thread_id="t-patent",
            step_id="handoff-late",
            agent="patent",
            phase="handoff",
        )
        late = await p2.door.call(
            ctx,
            "packets.request_send",
            {"packet_id": old["INV-1"].id, "version": old["INV-1"].version},
        )
        blocked = (
            SendState.BLOCKED
            if late.outcome is ToolOutcome.FAILED
            else SendState.SENT  # the door should have refused a superseded packet
        )
        w.say(
            f"a late request to send the superseded v1 again -> {blocked.value}: {late.error}"
        )
        w.say(
            "\nDone. Every number above comes from stored records, not from model prose."
        )
        w.say()
        for line in render(await code_table(w)):
            w.say(line)
        result = await collect(w, old, statuses, blocked)
        if observe is not None:
            await observe(w, result)
        return result
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _status_by_invention(rows: list[ArtifactRecord]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for row in rows:
        for ref in row.inputs:
            if ref.id.startswith("INV-"):
                out.setdefault(ref.id, []).append(f"{row.kind}:{row.status.value}")
    return out


async def code_table(w: World) -> list[CodeRow]:
    """Who wrote the code of each skill step, from every process's stored code runs."""
    runs = [r for p in w.processes for r in await p.code_runs.list_for_user(USER)]
    ids = list(dict.fromkeys(r.step_id for r in runs))
    latest = [
        (await w.steps.history(USER, i))[-1]
        for i in ids
        if await w.steps.history(USER, i)
    ]
    return code_rows(latest, runs)


async def collect(
    w: World, old: dict[str, VersionRef], statuses: dict[str, str], old_send: SendState
) -> StoryResult:
    rows = await w.artifacts.list_for_user(USER)
    approvals = [
        a for i in w.approval_ids if (a := await w.approvals.get(USER, i)) is not None
    ]
    steps = await w.steps.list_for_run(USER, "patent-run")
    deliveries: dict[str, str] = {}
    for ref in old.values():
        receipt = await w.firm.query(send_key(ref))
        if receipt is not None:
            deliveries[str(ref)] = receipt.delivery_id
    packet = await w.artifacts.get(USER, old["INV-1"].id)
    assert packet is not None
    return StoryResult(
        stale=[
            VersionRef(id=r.artifact_id, version=r.version)
            for r in rows
            if r.status is ArtifactStatus.STALE
        ],
        by_invention=_status_by_invention(rows),
        stale_kinds=sorted({r.kind for r in rows if r.status is ArtifactStatus.STALE}),
        cancelled=[a.approval_id for a in approvals if a.status.value == "cancelled"],
        blocked=[
            s.step_id
            for s in steps
            if s.status is StepStatus.BLOCKED
            and s.blocker
            and "contributor" in s.blocker
        ],
        untouched=[
            VersionRef(id=r.artifact_id, version=r.version)
            for r in rows
            if r.artifact_id == old["INV-4"].id and r.status is ArtifactStatus.CURRENT
        ],
        deliveries=deliveries,
        new_packet=VersionRef(id=packet.artifact_id, version=packet.version),
        old_send=old_send,
        agents=sorted(statuses),
        research_status=statuses["research"],
        patent_status=statuses["patent"],
    )


class BootRecoveryBaseline:
    """First boot: records the fixtures as version 1 so later changes can be diffed."""

    def __init__(self, w: World, p: Process) -> None:
        self._w, self._p = w, p

    async def run(self) -> None:
        versions = CollectionVersioner(self._w.versions, self._w.clock)
        for name, members in DirCollections(self._w.fixtures).collections().items():
            await versions.record(name, members)
        self._w.say("first boot: fixture collections recorded as version 1")


class _Tee:
    """Collects everything the story prints, so the recording carries the same transcript."""

    def __init__(self, out: TextIO) -> None:
        self._out, self.lines = out, []

    def write(self, text: str) -> int:
        self.lines.append(text)
        return self._out.write(text)

    def flush(self) -> None:
        self._out.flush()


def load_recording(path: Path, directory: Path) -> RecordingStore:
    """Unpack a recording into a replay store, so the story can run again with no network."""
    store = RecordingStore(directory)
    for key, entry in json.loads(path.read_text())["calls"].items():
        store.write(key, entry)
    return store


async def record_live(
    path: Path,
    env: Mapping[str, str],
    out: TextIO,
    factory: ClientFactory | None = None,
) -> int:
    """Run the story against live Claude and write `path`. The key is read from `env` only.

    Each answer goes through `RecordingStore.write`, which refuses anything that looks like a
    key; the finished file is checked again, and for the exact key value, before it is kept.
    """
    key = env.get("ANTHROPIC_API_KEY", "")
    if factory is None:
        if not key:
            print(
                "ANTHROPIC_API_KEY is not set in the environment; nothing recorded.",
                file=out,
            )
            return 2
        factory = anthropic_client_factory(env)
    tee = _Tee(out)
    with tempfile.TemporaryDirectory(prefix="harness-rec-") as tmp:
        store = RecordingStore(Path(tmp) / "calls")

        def live(w: World) -> ModelPort:
            claude = RecordingModel(ClaudeModel(factory), store)
            return ModelSwitch(
                claude, w.model_calls, w.clock, "live", ClaudeModel.model_for
            )

        await story(live, tee)  # type: ignore[arg-type]  # _Tee has write and flush
        calls = {
            f.stem: json.loads(f.read_text())
            for f in sorted(store_dir(store).glob("*.json"))
        }
        doc: Json = {
            "mode": "live",
            "models": {"decisions": SONNET, "route_and_checks": HAIKU},
            "completed": True,
            "story": "".join(tee.lines).splitlines(),
            "calls": calls,
        }
        guard = RecordingStore(Path(tmp) / "final")
        guard.write("claude_run", doc)  # refuses key-like text
        text = (Path(tmp) / "final" / "claude_run.json").read_text()
        if key and key in text:
            raise UnsafeRecording("the recording contains the API key; not written")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    print(f"recorded {len(calls)} model calls to {path}", file=out)
    return 0


def store_dir(store: RecordingStore) -> Path:
    return store._dir  # the store has no listing method; the demo owns its folder


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", metavar="PATH", help="record a live Claude run to PATH"
    )
    args = parser.parse_args(argv)
    if args.live:
        return asyncio.run(record_live(Path(args.live), os.environ, sys.stdout))
    asyncio.run(story(build_model, sys.stdout))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
