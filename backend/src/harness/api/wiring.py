"""Composition root: the only place that picks adapters."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from harness.adapters.fake_model import FakeModel
from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryCheckpointStore,
    MemoryCodeRunStore,
    MemoryEventSink,
    MemoryEvidenceStore,
    MemoryModelCallStore,
    MemoryRunStore,
    MemoryStepStore,
    MemoryToolCallLog,
    SystemClock,
)
from harness.adapters.postgres import (
    Database,
    PgArtifactStore,
    PgCheckpointStore,
    PgCodeRunStore,
    PgEvidenceStore,
    PgModelCallStore,
    PgRunStore,
    PgStepStore,
    PgToolCallLog,
)
from harness.adapters.recording_model import RecordingModel
from harness.adapters.skills_dir import FilesystemSkills
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.adapters.tools.registry import build_toolbox
from harness.core.gateway import CallBudget, Gateway, backend_handlers, with_artifact_events
from harness.core.thin_path import Hook, ThinPath
from harness.ports import (
    ArtifactStore,
    CheckpointStore,
    CodeRunStore,
    EvidenceStore,
    ModelCallStore,
    RunStore,
    StepStore,
    ToolCallLog,
    ToolPort,
)

BACKEND = Path(__file__).resolve().parents[3]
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
    if database_url:
        db = Database(database_url)
        steps, artifacts, runs = PgStepStore(db), PgArtifactStore(db), PgRunStore(db)
        code_runs, tool_calls = PgCodeRunStore(db), PgToolCallLog(db)
        model_calls, checkpoints = PgModelCallStore(db), PgCheckpointStore(db)
        evidence = PgEvidenceStore(db)
    else:
        steps, artifacts, runs = MemoryStepStore(), MemoryArtifactStore(), MemoryRunStore()
        code_runs, tool_calls = MemoryCodeRunStore(), MemoryToolCallLog()
        model_calls, checkpoints = MemoryModelCallStore(), MemoryCheckpointStore()
        evidence = MemoryEvidenceStore()
    clock = SystemClock()
    events = MemoryEventSink()
    handlers = backend_handlers(build_toolbox(BACKEND / "fixtures", artifacts, clock))
    gateway = Gateway(
        with_artifact_events(handlers, events, clock),
        tool_calls,
        CallBudget(MAX_CALLS_PER_RUN),
        evidence,
        clock,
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
    return Wired(path, steps, artifacts, runs, tool_calls, model_calls, events, gateway)
