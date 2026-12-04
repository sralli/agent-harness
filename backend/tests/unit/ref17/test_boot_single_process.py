"""REF17: boot recovery runs in one process, and a run it fails leaves nothing open."""

from __future__ import annotations

import pytest
from tests.support import ALICE
from tests.unit.wp21.test_change_tracker import (
    T0,
    Fixtures,
    KillableFirm,
    Resumer,
    Sandbox,
    World,
    boot,
    run_row,
)

from harness.adapters.memory import MemoryRunStore, MemorySendLedger, MemoryStepStore
from harness.api.boot import BootLock
from harness.api.open_questions import OpenQuestions
from harness.domain.records import RunRecord, StepRecord
from harness.domain.types import RunStatus, StepStatus


def step(step_id: str, status: StepStatus, blocker: str | None = None) -> StepRecord:
    return StepRecord(
        step_id=step_id, run_id="r9", thread_id="t9", user_id=ALICE, agent="patent",
        phase="p", status=status, blocker=blocker, next_action="ask_user", started_at=T0,
    )  # fmt: skip


class Broken:
    async def resume(self, run: RunRecord) -> None:
        raise RuntimeError("no checkpoint")


async def test_a_failed_run_closes_its_open_steps_and_its_question_is_not_open() -> None:
    w = World()
    runs, steps = MemoryRunStore(), MemoryStepStore()
    await runs.put(run_row("r9", "t9", RunStatus.RUNNING))
    await steps.append(step("s-run", StepStatus.RUNNING))
    await steps.append(step("s-ask", StepStatus.WAITING, blocker="Which segment?"))
    await steps.append(step("s-done", StepStatus.DONE))
    rec, _ = boot(w, MemorySendLedger(), KillableFirm(), runs, Resumer(), Sandbox(), Fixtures({}))
    rec._resumer = Broken()  # pyright: ignore[reportPrivateUsage]
    rec._steps = steps  # pyright: ignore[reportPrivateUsage]
    await rec.run()
    rows = {s.step_id: s for s in await steps.list_for_run(ALICE, "r9")}
    assert (
        rows["s-run"].status is StepStatus.FAILED and rows["s-run"].blocker == "process restarted"
    )
    assert rows["s-ask"].status is StepStatus.FAILED
    assert rows["s-done"].status is StepStatus.DONE
    assert await OpenQuestions(runs, steps).find(ALICE, "t9") is None


async def test_a_question_of_a_failed_run_is_skipped_even_with_its_step_still_waiting() -> None:
    runs, steps = MemoryRunStore(), MemoryStepStore()
    await runs.put(run_row("r9", "t9", RunStatus.FAILED))
    await steps.append(step("s-ask", StepStatus.WAITING, blocker="Which segment?"))
    assert await OpenQuestions(runs, steps).find(ALICE, "t9") is None


@pytest.mark.db
async def test_only_one_process_holds_the_boot_lock(database_url: str) -> None:
    first, second = BootLock(database_url), BootLock(database_url)
    assert await first.acquire() is True
    assert await second.acquire() is False  # the app runs as one process
    await first.release()
    assert await second.acquire() is True  # the lock dies with its holder
    await second.release()


async def test_without_a_database_the_lock_is_always_free() -> None:
    assert await BootLock(None).acquire() is True
