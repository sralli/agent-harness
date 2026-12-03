"""The thin path: message -> ... -> one artifact -> StepRecords, and restart resumes it."""

import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import pytest
from tests.support import ALICE, BOB

from harness.api.wiring import build
from harness.domain.types import EventKind, RunStatus, StepStatus

BACKEND = Path(__file__).resolve().parents[2]
PHASES = ["route", "choose", "run_skill", "finish"]
DEMO_USER = UUID("00000000-0000-4000-8000-000000000001")  # the CLI's default --user


async def test_in_memory_path_saves_one_artifact_and_all_steps() -> None:
    wired = build(None)
    steps = await wired.path.run(ALICE, "t1", "run1", "who sells occupancy sensors?")
    assert [s.phase for s in steps] == PHASES
    assert all(s.status is StepStatus.DONE for s in steps)
    assert all(s.finished_at is not None and s.thread_id == "t1" for s in steps)
    saved = await wired.artifacts.list_for_user(ALICE)
    assert len(saved) == 1
    assert steps[2].outputs == [saved[0].artifact_id and steps[2].outputs[0]]
    assert (steps[2].outputs[0].id, steps[2].outputs[0].version) == (saved[0].artifact_id, 1)
    assert steps[2].skill == "demo-echo@1" and steps[2].code_hash
    run = await wired.runs.get(ALICE, "run1")
    assert run and run.status is RunStatus.DONE
    assert [e.kind for e in wired.events.events] == [
        EventKind.CODE_STARTED,
        EventKind.ARTIFACT_SAVED,
        EventKind.CODE_FINISHED,
    ]
    assert len(await wired.tool_calls.list_for_run(ALICE, "run1")) == 1


async def test_another_user_sees_nothing() -> None:
    wired = build(None)
    await wired.path.run(ALICE, "t1", "run1", "hello")
    assert await wired.artifacts.list_for_user(BOB) == []
    assert await wired.steps.list_for_run(BOB, "run1") == []
    assert await wired.runs.get(BOB, "run1") is None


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
    mid = {s.phase: s for s in await wired.steps.list_for_run(DEMO_USER, "crash1")}
    assert mid["run_skill"].status is StepStatus.RUNNING  # interrupted, not finished
    assert len(await wired.artifacts.list_for_user(DEMO_USER)) == 1
    crashed = await wired.runs.list_unfinished()
    assert "crash1" in {r.run_id for r in crashed}  # recovery can find it

    # New process, same run id: resumes from the Postgres checkpoint.
    resumed = _cli(database_url, "run", "--run", "crash1")
    assert resumed.returncode == 0, resumed.stderr

    steps = await wired.steps.list_for_run(DEMO_USER, "crash1")
    assert [s.phase for s in steps] == PHASES
    assert all(s.status is StepStatus.DONE for s in steps)
    # The crash rerun is the same attempt; history keeps both starts.
    assert steps[2].attempt == 1
    history = await wired.steps.history(DEMO_USER, steps[2].step_id)
    assert [h.status for h in history] == [StepStatus.RUNNING, StepStatus.RUNNING, StepStatus.DONE]
    assert history[0].started_at == history[1].started_at  # the step's start is kept
    saved = await wired.artifacts.list_for_user(DEMO_USER)
    assert len(saved) == 1  # ...without a second artifact
    assert [(o.id, o.version) for o in steps[2].outputs] == [(saved[0].artifact_id, 1)]
    assert len(await wired.tool_calls.list_for_run(DEMO_USER, "crash1")) == 1  # call key reused
    done = await wired.runs.get(DEMO_USER, "crash1")
    assert done and done.status is RunStatus.DONE


@pytest.mark.db
async def test_finished_run_run_again_does_nothing_new(database_url: str) -> None:
    wired = build(database_url)
    user = UUID("00000000-0000-4000-8000-0000000000f9")
    await wired.path.run(user, "t", "done1", "hi")
    await wired.path.run(user, "t", "done1", "hi")
    assert len(await wired.artifacts.list_for_user(user)) == 1
    assert len(await wired.steps.list_for_run(user, "done1")) == 4
