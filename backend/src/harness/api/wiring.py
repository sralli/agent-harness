"""Composition root: the only place that picks adapters."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from harness.adapters.fake_model import FakeModel
from harness.adapters.memory import (
    MemoryArtifactStore,
    MemoryCheckpointStore,
    MemoryStepStore,
)
from harness.adapters.postgres import Database, PgArtifactStore, PgCheckpointStore, PgStepStore
from harness.adapters.skills_dir import FilesystemSkills
from harness.adapters.stub_gateway import StubGateway
from harness.adapters.subprocess_sandbox import SubprocessSandbox
from harness.core.thin_path import Hook, ThinPath
from harness.ports import ArtifactStore, StepStore

BACKEND = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Wired:
    path: ThinPath
    steps: StepStore
    artifacts: ArtifactStore


def build(database_url: str | None, hook: Hook | None = None) -> Wired:
    """Postgres-backed when a URL is given, in-memory fakes otherwise."""
    if database_url:
        db = Database(database_url)
        steps: StepStore = PgStepStore(db)
        artifacts: ArtifactStore = PgArtifactStore(db)
        checkpoints = PgCheckpointStore(db)
    else:
        steps, artifacts, checkpoints = (
            MemoryStepStore(),
            MemoryArtifactStore(),
            MemoryCheckpointStore(),
        )
    path = ThinPath(
        model=FakeModel(),
        sandbox=SubprocessSandbox(StubGateway(artifacts)),
        skills=FilesystemSkills(BACKEND / "skills"),
        steps=steps,
        checkpoints=checkpoints,
        **({"hook": hook} if hook else {}),
    )
    return Wired(path=path, steps=steps, artifacts=artifacts)
