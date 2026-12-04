"""The fake-model demo story, with every skill run it made, for the contract tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from unittest.mock import patch

from tests.support import ALICE
from tests.unit.test_chat_endpoint import Chat, patent_story

from harness.adapters.memory import MemoryCodeRunStore, MemoryEvidenceStore
from harness.api import wiring
from harness.domain.results import CodeRunResult, SdkCall
from harness.domain.types import CodeRunStatus


@dataclass(frozen=True)
class SkillRun:
    skill: str  # the skill name, without its version
    run: CodeRunResult


@dataclass(frozen=True)
class Story:
    chat: Chat
    evidence: MemoryEvidenceStore  # the store the tool door wrote the fetched sources to
    runs: list[SkillRun]


def keeping[T](made: list[T], cls: Callable[[], T]) -> Callable[[], T]:
    def make() -> T:
        made.append(cls())
        return made[-1]

    return make


async def tell_story() -> Story:
    """A Research run, then a Patent run through selection, forms, packets and the send."""
    evidence: list[MemoryEvidenceStore] = []
    code_runs: list[MemoryCodeRunStore] = []
    with (  # the chat stack builds its own stores; keep the two it does not expose
        patch.object(wiring, "MemoryEvidenceStore", keeping(evidence, MemoryEvidenceStore)),
        patch.object(wiring, "MemoryCodeRunStore", keeping(code_runs, MemoryCodeRunStore)),
    ):
        chat = Chat()
    await chat.say("t-r", "Research who already solves room occupancy sensing.")
    await patent_story(chat)
    out: list[SkillRun] = []
    for run in await chat.stack.runs.list_for_user(ALICE):
        for step in await chat.stack.steps.list_for_run(ALICE, run.run_id):
            if not (step.skill and step.code_hash):
                continue
            row = await code_runs[0].get(ALICE, step.step_id, step.code_hash)
            if row is None:
                continue
            result = CodeRunResult(
                code_hash=row.code_hash,
                status=CodeRunStatus(row.status),
                calls=[SdkCall.model_validate(c) for c in row.calls],
                result=row.result,
                error=row.error,
            )
            out.append(SkillRun(step.skill.split("@")[0], result))
    return Story(chat, evidence[0], out)
