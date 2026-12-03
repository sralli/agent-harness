"""The tool catalog as Claude tool definitions, and Claude's tool-use reply as a decision.

Names: Claude allows letters, digits, `_` and `-`, so `artifacts.save` is sent as
`artifacts__save`. `finish_skill` is the one extra tool: it ends the step.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from harness.domain.errors import NotFound
from harness.domain.tools import CATALOG

FINISH = "finish_skill"
_SEP = "__"
type ToolDef = dict[str, Any]  # Any: the Anthropic tool definition JSON


def wire_name(tool: str) -> str:
    return tool.replace(".", _SEP)


def catalog_name(wire: str) -> str:
    return wire.replace(_SEP, ".")


def tool_definitions(names: Iterable[str]) -> list[ToolDef]:
    """One definition per named catalog tool (description, JSON schema from its input model),
    then `finish_skill`. Raises NotFound for a name the catalog does not have."""
    defs: list[ToolDef] = []
    for name in names:
        spec = CATALOG.get(name)
        if spec is None:
            raise NotFound(f"tool {name!r} is not in the catalog")
        defs.append(
            {
                "name": wire_name(name),
                "description": spec.description,
                "input_schema": spec.input_model.model_json_schema(),
            }
        )
    defs.append(
        {
            "name": FINISH,
            "description": "End the step. Give the result text, or `error` if it cannot be done.",
            "input_schema": {
                "type": "object",
                "properties": {"result": {"type": "string"}, "error": {"type": "string"}},
                "additionalProperties": False,
            },
        }
    )
    return defs


def decision_from_reply(calls: list[dict[str, Any]], text: str) -> dict[str, Any]:  # Any: JSON
    """The first tool use is the answer. No tool use ends the step with the text as its result."""
    if not calls:
        return {"action": {"kind": "finish", "result": text}}
    name, args = str(calls[0]["name"]), dict(calls[0].get("args") or {})
    if name == FINISH:
        error = args.get("error")
        return {"action": {"kind": "finish", "result": str(args.get("result", "")), "error": error}}
    return {"action": {"kind": "call_tool", "tool": catalog_name(name), "args": args}}


def history_text(facts: dict[str, Any]) -> str:  # Any: JSON facts
    return json.dumps(facts, sort_keys=True, default=str)
