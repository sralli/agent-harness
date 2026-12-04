"""Helpers: check a story run's saved artifacts after changing one of them."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from uuid import UUID

from tests.support import ALICE, make_ctx
from tests.unit.ref27.story import SkillRun, Story

from harness.adapters.memory import MemoryArtifactStore
from harness.adapters.skills_dir import FilesystemSkills
from harness.api.legal_boundary import LegalBoundary
from harness.api.wiring import BACKEND
from harness.core.loop.step_checks import CheckFailure, ContractChecker
from harness.domain.results import CodeRunResult, Skill

SKILLS = FilesystemSkills(BACKEND / "skills")
LEGAL = LegalBoundary(BACKEND / "skills")

type Json = Any  # Any: parsed JSON of a saved artifact


def skill_run(story: Story, name: str) -> SkillRun:
    return [r for r in story.runs if r.skill == name][-1]


def saved_refs(run: CodeRunResult) -> set[tuple[str, int | None]]:
    refs: set[tuple[str, int | None]] = set()
    for call in run.calls:
        data = call.result.data
        if "artifact_id" in data and "version" in data:
            refs.add((str(data["artifact_id"]), int(data["version"])))
        elif "form_id" in data:
            refs.add((str(data["form_id"]), None))
    return refs


async def checked(
    story: Story,
    skill_name: str,
    mutate: Callable[[Json], None] | None = None,
    kind: str | None = None,
    user: UUID = ALICE,
) -> list[CheckFailure]:
    """Check the story's run of `skill_name`, with `mutate` applied to the content of the
    artifact of `kind` (default: the skill's first declared kind) in a copy of the store."""
    skill = SKILLS.load(skill_name)
    run = skill_run(story, skill_name).run
    target = kind or skill.outputs[0].kind.rstrip("*")
    store = MemoryArtifactStore()
    for row in await story.chat.stack.artifacts.list_for_user(ALICE):
        changed = row
        if mutate is not None and row.kind.startswith(target):
            body = json.loads(row.content)
            mutate(body)
            changed = row.model_copy(update={"content": json.dumps(body, sort_keys=True)})
        await store.save(changed)
    checker = ContractChecker(store, story.evidence, LEGAL)
    return await checker.check(make_ctx(user=user), skill, run)


def named(failures: list[CheckFailure], check: str) -> list[str]:
    return [f.detail for f in failures if f.check == check]


def checker_for(story: Story, store: MemoryArtifactStore) -> ContractChecker:
    return ContractChecker(store, story.evidence, LEGAL)


def skill_of(name: str) -> Skill:
    return SKILLS.load(name)
