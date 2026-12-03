"""The thin path: message -> ... -> one artifact -> StepRecords, and restart resumes it."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

from harness.api.wiring import build
from harness.domain.types import StepStatus

BACKEND = Path(__file__).resolve().parents[2]
PHASES = ["route", "choose", "run_skill", "finish"]


async def test_in_memory_path_saves_one_artifact_and_all_steps() -> None:
    wired = build(None)
    steps = await wired.path.run("u1", "run1", "who sells occupancy sensors?")
    assert [s.phase for s in steps] == PHASES
    assert all(s.status is StepStatus.DONE for s in steps)
    assert len(await wired.artifacts.list_for_user("u1")) == 1


async def test_another_user_sees_nothing() -> None:
    wired = build(None)
    await wired.path.run("u1", "run1", "hello")
    assert await wired.artifacts.list_for_user("u2") == []
    assert await wired.steps.list_for_run("u2", "run1") == []


def _cli(url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ["PATH"],
        "HARNESS_DATABASE_URL": url,
        "PYTHONPATH": f"{BACKEND / 'src'}:{BACKEND}",
    }
    return subprocess.run(
        [sys.executable, "-m", "harness.api.demo", *args],
        env=env,
        capture_output=True,
        text=True,
        cwd=BACKEND,
    )


@pytest.mark.db
async def test_killed_mid_run_then_restarted_finishes_with_one_artifact(database_url: str) -> None:
    # Kill the process right after the skill's artifact is saved, before the step is marked done.
    killed = _cli(database_url, "run", "--run", "crash1", "--crash-at", "after_work:run_skill")
    assert killed.returncode == 137, killed.stderr

    wired = build(database_url)
    mid = {s.phase: s for s in await wired.steps.list_for_run("demo-user", "crash1")}
    assert mid["run_skill"].status is StepStatus.RUNNING  # interrupted, not finished
    assert len(await wired.artifacts.list_for_user("demo-user")) == 1

    # New process, same run id: resumes from the Postgres checkpoint.
    resumed = _cli(database_url, "run", "--run", "crash1")
    assert resumed.returncode == 0, resumed.stderr

    steps = await wired.steps.list_for_run("demo-user", "crash1")
    assert [s.phase for s in steps] == PHASES
    assert all(s.status is StepStatus.DONE for s in steps)
    assert steps[2].attempt == 2  # the interrupted step ran again...
    assert (
        len(await wired.artifacts.list_for_user("demo-user")) == 1
    )  # ...without a second artifact
    assert steps[2].outputs == [
        f"artifact:{(await wired.artifacts.list_for_user('demo-user'))[0].artifact_id}"
    ]


@pytest.mark.db
async def test_finished_run_run_again_does_nothing_new(database_url: str) -> None:
    wired = build(database_url)
    await wired.path.run("u9", "done1", "hi")
    await asyncio.sleep(0)
    await wired.path.run("u9", "done1", "hi")
    assert len(await wired.artifacts.list_for_user("u9")) == 1
    assert len(await wired.steps.list_for_run("u9", "done1")) == 4
