"""What the model is shown of a step's inputs, so it never has to guess: the documents the skill
names, read through the tool door (user-scoped, logged, budgeted like any call)."""

from __future__ import annotations

import re
from typing import Any

from harness.domain.context import StepContext
from harness.domain.results import Skill
from harness.domain.types import ToolOutcome
from harness.ports import ToolPort

SAMPLE_LINES = 40
SAMPLE_CHARS = 4000
MAX_DOCS = 6
_ID = re.compile(r"`([a-z0-9_-]+/[a-z0-9_.-]*)`")


def mentioned_ids(skill: Skill) -> list[str]:
    """Document ids (or id prefixes ending in `/`) the skill's instructions name in backticks."""
    return list(dict.fromkeys(i.rstrip(".") for i in _ID.findall(skill.instructions)))


def trim(text: str) -> tuple[str, bool]:
    """The first lines of a document, whole when it is small."""
    head = "\n".join(text.splitlines()[:SAMPLE_LINES])[:SAMPLE_CHARS]
    return head, head != text


async def document_samples(
    tools: ToolPort, ctx: StepContext, skill: Skill
) -> list[dict[str, Any]]:  # Any: JSON handed to the model
    """A sample of each document the skill names, as `{id, text, trimmed}`."""
    if "docs.read" not in skill.tools:
        return []
    view = ctx.model_copy(update={"allowed_tools": ("docs.read",)})
    wanted = mentioned_ids(skill)
    # a folder is listed by the model itself; a name with an extension is a file, not a document id
    ids = [i for i in wanted if not i.endswith("/") and "." not in i.rsplit("/", 1)[-1]]
    out: list[dict[str, Any]] = []  # Any: JSON
    for doc_id in list(dict.fromkeys(ids))[:MAX_DOCS]:
        read = await tools.call(view, "docs.read", {"id": doc_id})
        if read.outcome is not ToolOutcome.OK:
            out.append({"id": doc_id, "text": f"Unknown: {read.error}", "trimmed": False})
            continue
        text, cut = trim(str(read.data.get("text", "")))
        out.append({"id": doc_id, "text": text, "trimmed": cut})
    return out
