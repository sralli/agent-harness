"""What tool mode tells the model about a step's input artifacts: refs and a compact summary.

Code mode's scripts read their inputs themselves through the SDK. A tool-mode model cannot, unless
it is told which artifacts exist, so the loop hands it id, kind, version and a short summary.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from harness.core.loop.deps import ref_of
from harness.ports import ArtifactStore

SUMMARY_CHARS = 240
UNKNOWN = "Unknown: the skill states no input"


def _shape(content: str) -> str:
    """Top-level keys and list sizes for JSON; the first characters for anything else."""
    try:
        data: Any = json.loads(content)  # Any: arbitrary JSON from an artifact
    except ValueError:
        return content[:SUMMARY_CHARS]
    if isinstance(data, dict):
        parts = [
            f"{k}[{len(v)}]" if isinstance(v, list) else str(k)  # pyright: ignore[reportUnknownArgumentType]
            for k, v in data.items()  # pyright: ignore[reportUnknownVariableType]
        ]
        return ("keys: " + ", ".join(parts))[:SUMMARY_CHARS]
    if isinstance(data, list):
        return f"list of {len(data)}"  # pyright: ignore[reportUnknownArgumentType]
    return str(data)[:SUMMARY_CHARS]


def required_inputs(instructions: str) -> str:
    """The skill's own statement of what it needs: its paragraph that starts with `Input`."""
    for block in instructions.split("\n\n"):
        if block.lstrip().lower().startswith("input"):
            return " ".join(block.split())
    return UNKNOWN


def _with_content(entry: dict[str, Any], content: str, cap: int) -> dict[str, Any]:  # Any: JSON
    """Adds the artifact's content, cut to `cap` characters with a note when it was cut."""
    entry["content"] = content[:cap]
    if len(content) > cap:
        entry["content_note"] = f"trimmed to {cap} of {len(content)} characters; read the rest"
    return entry


async def input_artifacts(
    store: ArtifactStore, user_id: UUID, refs: list[str], content_chars: int = 0
) -> list[dict[str, Any]]:  # Any: JSON handed to the model
    """One entry per saved artifact ref (`id@version`): id, kind, version, summary. With
    `content_chars`, each entry also carries the content, cut to that many characters."""
    out: list[dict[str, Any]] = []  # Any: JSON
    for text in dict.fromkeys(refs):
        ref = ref_of(text)
        row = await store.get(user_id, ref.id, ref.version)
        if row is None:  # keep the ref: the model must see the input is missing, not fewer inputs
            out.append(
                {
                    "artifact_id": ref.id,
                    "kind": "Unknown",
                    "version": ref.version,
                    "summary": "Unknown: not found",
                }
            )
            continue
        entry: dict[str, Any] = {  # Any: JSON
            "artifact_id": row.artifact_id,
            "kind": row.kind,
            "version": row.version,
            "summary": _shape(row.content),
        }
        out.append(_with_content(entry, row.content, content_chars) if content_chars else entry)
    return out
