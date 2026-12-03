"""The tool catalog as Claude tool definitions, and Claude's tool-use reply as a decision.

Names: Claude allows letters, digits, `_` and `-`, so `artifacts.save` is sent as
`artifacts__save`. `finish_skill` is the one extra tool: it ends the step.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any, cast

from harness.domain.errors import NotFound
from harness.domain.tools import CATALOG

FINISH = "finish_skill"
_SEP = "__"
type ToolDef = dict[str, Any]  # Any: the Anthropic tool definition JSON


def wire_name(tool: str) -> str:
    return tool.replace(".", _SEP)


def catalog_name(wire: str) -> str:
    return wire.replace(_SEP, ".")


def _strict(node: object) -> object:
    """Close every object schema (additionalProperties false, required present) for strict tools."""
    if isinstance(node, dict):
        out = {str(k): _strict(v) for k, v in cast(dict[object, object], node).items()}
        if out.get("type") == "object" and "properties" in out:  # not a map (additionalProperties)
            out["additionalProperties"] = False
            out.setdefault("required", [])
        return out
    if isinstance(node, list):
        return [_strict(v) for v in cast(list[object], node)]
    return node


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
                "strict": True,
                "input_schema": _strict(spec.input_model.model_json_schema()),
            }
        )
    defs.append(
        {
            "name": FINISH,
            "strict": True,
            "description": "End the step. Give the result text, or `error` if it cannot be done.",
            "input_schema": {
                "type": "object",
                "properties": {"result": {"type": "string"}, "error": {"type": "string"}},
                "required": ["result"],
                "additionalProperties": False,
            },
        }
    )
    return defs


def _failed(why: str) -> dict[str, Any]:  # Any: JSON
    return {"action": {"kind": "finish", "error": why}}


def decision_from_reply(calls: list[dict[str, Any]], text: str) -> dict[str, Any]:  # Any: JSON
    """Exactly one tool use is the answer. Anything else fails the step, never passes it:
    text with no tool use (a refusal, a question, a plan), several tool uses, or `finish_skill`
    without a result."""
    if not calls:
        snippet = text.strip()[:200]
        return _failed(f"model ended the turn without a tool call: {snippet!r}")
    if len(calls) > 1:
        return _failed(f"model made {len(calls)} tool calls in one turn; one is allowed")
    name, args = str(calls[0]["name"]), dict(calls[0].get("args") or {})
    if name == FINISH:
        error = args.get("error")
        if not error and "result" not in args:
            return _failed("finish_skill was called without a result")
        return {"action": {"kind": "finish", "result": str(args.get("result", "")), "error": error}}
    return {"action": {"kind": "call_tool", "tool": catalog_name(name), "args": args}}


def history_text(facts: dict[str, Any]) -> str:  # Any: JSON facts
    return json.dumps(facts, sort_keys=True, default=str)
