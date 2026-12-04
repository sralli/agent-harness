"""Composition root: the only place that picks adapters."""

from __future__ import annotations

import logging
import shutil
import tempfile
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from harness.adapters.counsel.postgres_firm import PostgresCounselFirm
from harness.adapters.fake_model import FakeModel
from harness.adapters.memory import (
    MemoryApprovalStore,
    MemoryArtifactStore,
    MemoryCheckpointStore,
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
    UuidIds,
)
from harness.adapters.models import ClaudeModel, RecordingStore, ReplayModel
from harness.adapters.models.claude import anthropic_client_factory
from harness.adapters.models.fake_rules import register_fake_rules
from harness.adapters.plugins.agents import YamlAgentRegistry
from harness.adapters.plugins.skills import PluginSkills
from harness.adapters.postgres import (
    Database,
    PgApprovalStore,
    PgArtifactStore,
    PgCheckpointStore,
    PgCodeRunStore,
    PgCollectionVersionStore,
    PgEvidenceStore,
    PgModelCallStore,
    PgRunStore,
    PgSendLedger,
    PgStepStore,
    PgToolCallLog,
)
from harness.adapters.recording_model import RecordingModel
from harness.adapters.skills_dir import FilesystemSkills
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools.registry import build_toolbox
from harness.api.agui import RunEventBuffer
from harness.api.approval_flow import ApprovalFlow
from harness.api.boot import BootLock, build_boot, recover
from harness.api.capabilities import Capabilities
from harness.api.change_command import ChangeCommand
from harness.api.chat_graph import ChatGraph
from harness.api.documents.files import OutputWriter
from harness.api.documents.service import DocumentService
from harness.api.gap_questions import GapQuestions
from harness.api.legal_boundary import LegalBoundary
from harness.api.mode_events import ModeStamped
from harness.api.open_questions import OpenQuestions
from harness.api.patent_handoff import PatentHandoff
from harness.api.readiness_command import ReadinessCommand
from harness.api.recheck_command import RecheckCommand
from harness.api.run_report import RunReport
from harness.api.settings import code_writer, execution_mode
from harness.core.approvals import ApprovalService, SendApprovalRaiser, SendOnce
from harness.core.gateway import (
    CallBudget,
    EventingGateway,
    Gateway,
    backend_handlers,
    with_artifact_events,
)
from harness.core.loop import ContextSettings, LoopDeps, ModuleGates, ParentLoop
from harness.core.loop.step_checks import ContractChecker
from harness.core.loop.thread_outputs import ThreadOutputs
from harness.core.models import FakeEngine, ModelSwitch, RuleRegistry
from harness.core.router import Router
from harness.core.skills import SkillResolver
from harness.core.thin_path import Hook, ThinPath
from harness.domain.errors import MissingSetting
from harness.domain.types import Purpose
from harness.ports import (
    ApprovalStore,
    ArtifactStore,
    CheckpointStore,
    Clock,
    CodeRunStore,
    CollectionVersionStore,
    DeliveryPort,
    EvidenceStore,
    IdFactory,
    ModelCallStore,
    ModelPort,
    RunStore,
    SendLedger,
    StepStore,
    ToolCallLog,
    ToolPort,
)

log = logging.getLogger("harness.wiring")
BACKEND = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT_DIR = BACKEND / "var" / "outputs"  # HARNESS_OUTPUT_DIR overrides it
MAX_CALLS_PER_RUN = 200


@dataclass(frozen=True)
class Wired:
    path: ThinPath
    steps: StepStore
    artifacts: ArtifactStore
    runs: RunStore
    tool_calls: ToolCallLog
    model_calls: ModelCallStore
    events: MemoryEventSink
    gateway: ToolPort
    approvals: ApprovalService


def build(database_url: str | None, hook: Hook | None = None) -> Wired:
    """Postgres-backed when a URL is given, in-memory fakes otherwise."""
    steps: StepStore
    artifacts: ArtifactStore
    runs: RunStore
    code_runs: CodeRunStore
    tool_calls: ToolCallLog
    model_calls: ModelCallStore
    checkpoints: CheckpointStore
    evidence: EvidenceStore
    approval_store: ApprovalStore
    if database_url:
        db = Database(database_url)
        steps, artifacts, runs = PgStepStore(db), PgArtifactStore(db), PgRunStore(db)
        code_runs, tool_calls = PgCodeRunStore(db), PgToolCallLog(db)
        model_calls, checkpoints = PgModelCallStore(db), PgCheckpointStore(db)
        evidence = PgEvidenceStore(db)
        approval_store = PgApprovalStore(db)
    else:
        steps, artifacts, runs = MemoryStepStore(), MemoryArtifactStore(), MemoryRunStore()
        code_runs, tool_calls = MemoryCodeRunStore(), MemoryToolCallLog()
        model_calls, checkpoints = MemoryModelCallStore(), MemoryCheckpointStore()
        evidence = MemoryEvidenceStore()
        approval_store = MemoryApprovalStore()
    clock = SystemClock()
    events = MemoryEventSink()
    approvals = ApprovalService(approval_store, clock, UuidIds())
    handlers = backend_handlers(build_toolbox(BACKEND / "fixtures", artifacts, clock))
    gateway = Gateway(
        with_artifact_events(handlers, events, clock),
        tool_calls,
        CallBudget(MAX_CALLS_PER_RUN),
        evidence,
        clock,
        approvals=SendApprovalRaiser(approvals, artifacts),
        agents=YamlAgentRegistry(BACKEND / "agents", BACKEND / "skills"),
    )
    path = ThinPath(
        model=RecordingModel(
            FakeModel(preferred_skill="demo-echo"), model_calls, clock, mode="fake"
        ),
        sandbox=SubprocessSandbox(gateway),
        skills=FilesystemSkills(BACKEND / "skills"),
        steps=steps,
        runs=runs,
        code_runs=code_runs,
        checkpoints=checkpoints,
        events=events,
        clock=clock,
        **({"hook": hook} if hook else {}),
    )
    return Wired(path, steps, artifacts, runs, tool_calls, model_calls, events, gateway, approvals)


@dataclass(frozen=True)
class ChatStack:
    """Everything POST /agui and the run history need. Postgres-backed when `build_chat` is given
    a database URL, in-memory otherwise (tests and the offline demo)."""

    graph: ChatGraph
    capabilities: Capabilities
    buffer: RunEventBuffer
    steps: StepStore
    runs: RunStore
    artifacts: ArtifactStore
    tool_calls: ToolCallLog
    approvals: ApprovalStore
    ledger: SendLedger
    firm: DeliveryPort
    sender: SendOnce
    ids: IdFactory
    clock: Clock
    model_mode: str
    documents: DocumentService
    open: Callable[[], Awaitable[None]]  # run once in the serving event loop
    close: Callable[[], Awaitable[None]]


def opener(
    pool: AsyncConnectionPool[Any] | None,
    saver: BaseCheckpointSaver[Any],
    restore: Callable[[], Awaitable[None]],
    boot: Callable[[], Awaitable[None]],
    lock: BootLock,
) -> Callable[[], Awaitable[None]]:
    async def open_() -> None:
        if pool is not None and isinstance(saver, AsyncPostgresSaver):
            await pool.open()
            await saver.setup()
        await restore()  # working fixtures back to the recorded collection version
        if await lock.acquire():  # one process recovers; the app runs as a single process
            await boot()  # settle sends left in intent, mark runs the last process left mid-step
        else:
            log.warning("boot recovery skipped: another process holds the boot lock")

    return open_


def closer(pool: AsyncConnectionPool[Any] | None, lock: BootLock) -> Callable[[], Awaitable[None]]:
    async def close() -> None:
        await lock.release()
        if pool is not None:
            await pool.close()

    return close


def _named(name: str) -> Callable[[Purpose], str]:
    return lambda _purpose: name


def build_model(
    mode: str, env: Mapping[str, str], model_calls: ModelCallStore, clock: Clock
) -> ModelPort:
    """fake (default), replay (recorded answers, offline) or live (Claude, key from `env`)."""
    port: ModelPort
    model_for: Callable[[Purpose], str]
    if mode == "fake":
        registry = RuleRegistry()
        register_fake_rules(registry)
        port, model_for = FakeEngine(registry), _named("fake")
    elif mode == "replay":
        folder = Path(
            env.get("HARNESS_RECORDINGS_DIR", str(BACKEND.parent / "recordings" / "calls"))
        )
        port, model_for = ReplayModel(RecordingStore(folder)), _named("replay")
    elif mode == "live":
        if not env.get("ANTHROPIC_API_KEY"):
            raise MissingSetting("ANTHROPIC_API_KEY is not set (HARNESS_MODEL_MODE=live)")
        port, model_for = ClaudeModel(anthropic_client_factory(env)), ClaudeModel.model_for
    else:
        raise MissingSetting(f"HARNESS_MODEL_MODE must be fake, replay or live, not {mode!r}")
    return ModelSwitch(port, model_calls, clock, mode, model_for)


def build_chat(
    model_mode: str,
    env: Mapping[str, str],
    database_url: str | None = None,
    fixtures: Path | None = None,
    agents_dir: Path | None = None,
    skills_dir: Path | None = None,
) -> ChatStack:
    """The real parent loop, router, agents, skills, tool door, approvals and tracker events.

    Postgres-backed when a URL is given, in-memory otherwise (as `build` does). The LangGraph
    checkpoint is on Postgres too, and so is the mock counsel firm (its `firm_deliveries` table).
    Call `open` once in the serving loop: it opens the pool, restores the working fixtures and
    runs boot recovery. `agents_dir` and `skills_dir` default to the repo's own folders; an agent
    dropped into `agents_dir` is loaded with no other change.
    """
    clock, ids = SystemClock(), UuidIds()
    steps: StepStore
    runs: RunStore
    artifacts: ArtifactStore
    tool_calls: ToolCallLog
    model_calls: ModelCallStore
    code_runs: CodeRunStore
    evidence: EvidenceStore
    approvals: ApprovalStore
    ledger: SendLedger
    firm: DeliveryPort
    if database_url:
        db = Database(database_url)
        steps, runs, artifacts = PgStepStore(db), PgRunStore(db), PgArtifactStore(db)
        tool_calls, model_calls = PgToolCallLog(db), PgModelCallStore(db)
        code_runs, evidence = PgCodeRunStore(db), PgEvidenceStore(db)
        approvals, ledger = PgApprovalStore(db), PgSendLedger(db)
        versions: CollectionVersionStore = PgCollectionVersionStore(db)
        firm = PostgresCounselFirm(db, clock, ids)
    else:
        steps, runs, artifacts = MemoryStepStore(), MemoryRunStore(), MemoryArtifactStore()
        tool_calls, model_calls = MemoryToolCallLog(), MemoryModelCallStore()
        code_runs, evidence = MemoryCodeRunStore(), MemoryEvidenceStore()
        approvals, ledger = MemoryApprovalStore(), MemorySendLedger()
        versions = MemoryCollectionVersionStore()
        firm = MemoryDelivery()
    buffer = RunEventBuffer()
    events = ModeStamped(buffer, model_mode)  # every tracker event says which model mode ran
    model = build_model(model_mode, env, model_calls, clock)
    source = fixtures or BACKEND / "fixtures"
    working = Path(tempfile.mkdtemp(prefix="harness-fixtures-")) / "fixtures"
    shutil.copytree(source, working, ignore=shutil.ignore_patterns("changes"))
    registry = YamlAgentRegistry(agents_dir or BACKEND / "agents", skills_dir or BACKEND / "skills")
    door = EventingGateway(
        Gateway(
            with_artifact_events(
                backend_handlers(build_toolbox(working, artifacts, clock)),
                events,
                clock,
            ),
            tool_calls,
            CallBudget(MAX_CALLS_PER_RUN),
            evidence,
            clock,
            agents=registry,
        ),
        events,
        clock,
    )
    sandbox = SubprocessSandbox(door)
    resolver = SkillResolver(registry, PluginSkills(skills_dir or BACKEND / "skills", registry))
    deps = LoopDeps(
        model=model,
        sandbox=sandbox,
        resolver=resolver,
        steps=steps,
        code_runs=code_runs,
        artifacts=artifacts,
        events=events,
        clock=clock,
        gates=ModuleGates(agents_dir or BACKEND / "agents"),
        mode=execution_mode(env),
        code_writer=code_writer(env),
        checker=ContractChecker(
            artifacts, evidence, LegalBoundary(BACKEND / "skills"), ThreadOutputs(runs, steps)
        ),
        tools=door,
        context=ContextSettings.from_env(env),
        model_calls=model_calls,
    )
    saver: BaseCheckpointSaver[Any]  # Any: LangGraph's checkpoint type
    pool: AsyncConnectionPool[Any] | None = None  # Any: psycopg connection type
    if database_url:
        pool = AsyncConnectionPool(
            database_url,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            open=False,
        )
        saver = AsyncPostgresSaver(pool)  # pyright: ignore[reportArgumentType]  # pool is accepted
    else:
        saver = InMemorySaver()
    loop = ParentLoop(deps, registry, Router(model, registry), runs, saver, clock)
    service = ApprovalService(approvals, clock, ids)
    handoff = PatentHandoff(deps, registry.get("patent"), service, artifacts, steps, runs)
    sender = SendOnce(approvals, artifacts, ledger, firm, clock)
    flow = ApprovalFlow(service, approvals, sender, ids)
    change = ChangeCommand(
        source, working, versions, runs, artifacts, steps, approvals, events, clock
    )
    recheck = RecheckCommand(handoff, runs, artifacts, steps, approvals, ids, clock)
    gaps = GapQuestions(handoff, artifacts, steps, clock)
    capabilities = Capabilities(registry)
    writer = OutputWriter(Path(env.get("HARNESS_OUTPUT_DIR") or DEFAULT_OUTPUT_DIR))
    boundary = LegalBoundary(BACKEND / "skills")  # the built-in check, whichever skills are loaded
    documents = DocumentService(artifacts, runs, steps, clock, writer, boundary)
    graph = ChatGraph(
        loop, handoff, flow, artifacts, runs, ids, change, recheck,
        OpenQuestions(runs, steps), gaps, ReadinessCommand(artifacts, gaps),
        RunReport(artifacts, steps, tool_calls, model, registry, clock, documents, boundary),
        capabilities, documents,
    )  # fmt: skip
    lock = BootLock(database_url or None)
    boot = build_boot(
        registry, sandbox, ledger, firm, versions, runs, artifacts, steps, approvals, events, clock
    )
    return ChatStack(
        graph,
        capabilities,
        buffer,
        steps,
        runs,
        artifacts,
        tool_calls,
        approvals,
        ledger,
        firm,
        sender,
        ids,
        clock,
        model_mode,
        documents,
        opener(pool, saver, change.restore, lambda: recover(boot), lock),
        closer(pool, lock),
    )
