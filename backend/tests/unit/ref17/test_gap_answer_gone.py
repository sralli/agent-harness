"""REF17: answering a gap question that is no longer open is a bad answer, not a 500."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from tests.support import ALICE

from harness.adapters.memory import MemoryArtifactStore, MemoryStepStore, SystemClock
from harness.api.approval_flow import BadAnswer
from harness.api.chat_cards import question_card
from harness.api.gap_questions import GapQuestions
from harness.domain.records import ArtifactRecord


async def _save(store: MemoryArtifactStore, kind: str, content: dict[str, Any]) -> None:
    await store.save(
        ArtifactRecord(
            artifact_id=f"{kind}-1", version=1, kind=kind, user_id=ALICE,
            content=json.dumps(content), content_hash="h",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )  # fmt: skip


async def test_an_answer_for_a_question_that_is_gone_raises_bad_answer() -> None:
    store = MemoryArtifactStore()
    await _save(store, "selection", {"selected": ["INV-4"]})
    await _save(
        store,
        "gap-questions",
        {"questions": [{"candidate": "INV-4", "field": "f", "question": "Q?"}]},
    )
    gaps = GapQuestions(None, store, MemoryStepStore(), SystemClock())  # type: ignore[arg-type]
    stale = question_card("r1", "ask-r1-gap-INV-2-f", "Q?", [])  # that candidate is not selected
    with pytest.raises(BadAnswer):
        await gaps.answer(ALICE, "t1", stale, "an answer")
