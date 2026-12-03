"""Subtask ids and brief normalisation: same inputs, same ids, same order."""

from __future__ import annotations

from harness.domain.keys import stable_hash
from harness.domain.loop import SubagentBrief

MAX_CHECKS = 4


def subtask_id(brief: SubagentBrief) -> str:
    """hash(kind, canonical inputs). The kind is the result schema; inputs are sorted refs and
    the objective, so the order the model listed things in never changes the id."""
    refs = sorted(str(r) for r in brief.inputs)
    return stable_hash([brief.result_schema, brief.objective, refs])


def split_briefs(briefs: list[SubagentBrief]) -> tuple[list[SubagentBrief], list[SubagentBrief]]:
    """Re-id every brief, collapse duplicates, sort by id; (the first four, the rest)."""
    unique: dict[str, SubagentBrief] = {}
    for brief in briefs:
        sid = subtask_id(brief)
        unique.setdefault(sid, brief.model_copy(update={"subtask_id": sid}))
    ordered = [unique[sid] for sid in sorted(unique)]
    return ordered[:MAX_CHECKS], ordered[MAX_CHECKS:]


def normalise(briefs: list[SubagentBrief]) -> list[SubagentBrief]:
    """The briefs that will run."""
    return split_briefs(briefs)[0]
