from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from harness.adapters.memory import MemoryArtifactStore, SystemClock
from harness.adapters.tools import FaultSwitches, FixtureToolbox, build_toolbox

WORLD = Path(__file__).parent / "world"


@pytest.fixture
def world_dir(tmp_path: Path) -> Path:
    """A private copy, so a test can replace a fixture file."""
    dest = tmp_path / "world"
    shutil.copytree(WORLD, dest)
    return dest


@pytest.fixture
def faults() -> FaultSwitches:
    return FaultSwitches()


@pytest.fixture
def toolbox(world_dir: Path, faults: FaultSwitches) -> FixtureToolbox:
    return build_toolbox(world_dir, MemoryArtifactStore(), SystemClock(), faults)
