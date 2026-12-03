"""next_action: pick one turn action from the phase facts.

Facts: `phase` (str), `skills` (skills allowed in the phase, in order), `done_skills` (already
run), `items` (independent things to check, for example company names), `spawned` (bool, fan-out
already done) and `pending_question` (a dict with `question` and `options`).
Order: a pending question is asked; two or more items spawn sub-agents (at most four); then the
next skill that has not run; then the phase finishes.
"""

from __future__ import annotations

from typing import Any

from harness.adapters.models.fake_rules.facts import require, row, strings
from harness.domain.context import StepContext
from harness.domain.keys import stable_hash
from harness.domain.results import Limits, ModelInputs

MAX_SUBAGENTS = 4


def _brief(phase: str, group: list[str]) -> dict[str, Any]:  # Any: JSON brief
    body: dict[str, Any] = {  # Any: JSON brief
        "objective": f"{phase}: check {', '.join(group)}",
        "inputs": [],
        "boundaries": ["read-only: no saves, no sends", "do not leave the listed items"],
        "acceptance": [f"one result per item: {', '.join(group)}"],
        "budget": Limits().model_dump(mode="json"),
        "result_schema": "summarize",
    }
    return {"subtask_id": stable_hash(body), **body}


def split_items(items: list[str]) -> list[list[str]]:
    """Round-robin into at most four groups, so every item lands in exactly one brief."""
    count = min(len(items), MAX_SUBAGENTS)
    return [items[i::count] for i in range(count)]


def next_action_rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
    facts = inputs.facts
    phase = str(require(facts, "phase"))
    question = row(facts.get("pending_question"))
    if question.get("question"):
        ask = {
            "kind": "ask_user",
            "question": str(question["question"]),
            "options": strings(question.get("options")),
        }
        return {"action": ask}
    items = strings(facts.get("items"))
    if len(items) >= 2 and not facts.get("spawned"):
        briefs = [_brief(phase, g) for g in split_items(items)]
        return {"action": {"kind": "spawn_checks", "briefs": briefs}}
    done = set(strings(facts.get("done_skills")))
    for skill in strings(facts.get("skills")):
        if skill not in done:
            return {"action": {"kind": "run_skill", "skill": skill}}
    return {"action": {"kind": "finish_phase", "phase": phase}}
