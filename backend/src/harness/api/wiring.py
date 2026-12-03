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
    PgModelCallStore,
    PgRunStore,
    PgStepStore,
    PgToolCallLog,
)
from harness.adapters.recording_model import RecordingModel
from harness.adapters.skills_dir import FilesystemSkills
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.core.thin_path import Hook, ThinPath
from harness.ports import (
    ArtifactStore,
    CheckpointStore,
    CodeRunStore,
    ModelCallStore,
    RunStore,
    StepStore,
    ToolCallLog,
)

BACKEND = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Wired:
    path: ThinPath
    steps: StepStore
    artifacts: ArtifactStore
    runs: RunStore
    tool_calls: ToolCallLog
    model_calls: ModelCallStore
    events: MemoryEventSink


def build(database_url: str | None, hook: Hook | None = None) -> Wired:
    """Postgres-backed when a URL is given, in-memory fakes otherwise."""
    steps: StepStore
    artifacts: ArtifactStore
    runs: RunStore
    code_runs: CodeRunStore
    tool_calls: ToolCallLog
    model_calls: ModelCallStore
    checkpoints: CheckpointStore
    if database_url:
        db = Database(database_url)
        steps, artifacts, runs = PgStepStore(db), PgArtifactStore(db), PgRunStore(db)
        code_runs, tool_calls = PgCodeRunStore(db), PgToolCallLog(db)
        model_calls, checkpoints = PgModelCallStore(db), PgCheckpointStore(db)
    else:
        steps, artifacts, runs = MemoryStepStore(), MemoryArtifactStore(), MemoryRunStore()
        code_runs, tool_calls = MemoryCodeRunStore(), MemoryToolCallLog()
        model_calls, checkpoints = MemoryModelCallStore(), MemoryCheckpointStore()
    clock = SystemClock()
    events = MemoryEventSink()
    path = ThinPath(
        model=RecordingModel(
            FakeModel(preferred_skill="demo-echo"), model_calls, clock, mode="fake"
        ),
        sandbox=SubprocessSandbox(StubGateway(artifacts, tool_calls, clock, events)),
        skills=FilesystemSkills(BACKEND / "skills"),
        steps=steps,
        runs=runs,
        code_runs=code_runs,
        checkpoints=checkpoints,
        events=events,
        clock=clock,
        **({"hook": hook} if hook else {}),
    )
    return Wired(path, steps, artifacts, runs, tool_calls, model_calls, events)
