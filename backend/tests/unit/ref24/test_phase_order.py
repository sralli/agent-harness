"""REF24: the history carries the agent manifest's phase order, so the Plan tab never reorders."""

from __future__ import annotations

import pytest
from tests.support import ALICE
from tests.unit.ref18.test_welcome_and_report import patent_chat

from harness.api.agui.history import RunHistoryReader


@pytest.mark.asyncio
async def test_a_runs_history_lists_its_phases_in_manifest_order() -> None:
    chat = await patent_chat()
    stack = chat.stack
    reader = RunHistoryReader(
        stack.steps, stack.tool_calls, stack.artifacts, stack.runs, capabilities=stack.capabilities
    )
    run = (await stack.runs.list_for_thread(ALICE, "t-p"))[0]
    history = await reader.read(ALICE, run.run_id)
    assert history.phase_order[:8] == [
        "intake", "prior_art", "compare", "recommend", "select", "prepare", "packet", "handoff",
    ]  # fmt: skip
    assert {str(s["phase"]) for s in history.steps.values()} <= set(history.phase_order)
