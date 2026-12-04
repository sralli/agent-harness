"""The SDK reference the model reads when it writes code: one short line per allowed tool.

Built from the tool catalog, the same source as `harness_sdk` and `docs/tool-schemas.md`, so it
cannot drift from the tools the door accepts.
"""

from __future__ import annotations

from typing import Any

from harness.domain.tools import CATALOG, ToolSpec
from harness.domain.types import ToolKind

type Schema = dict[str, Any]  # Any: a JSON Schema fragment

_TYPES = {"string": "str", "integer": "int", "number": "float", "boolean": "bool", "null": "None"}
_REFS = ("VersionRef", "EntityRef")
HEADER = (
    "Import tools as `from harness_sdk import <group>`; call them with keyword arguments. "
    "A result is a plain dict. Report the step's result with `finish(text)` "
    "(`from harness_sdk import finish`). A tool that is not listed here is not available."
)


def _type(schema: Schema) -> str:
    if "$ref" in schema:
        name = str(schema["$ref"]).rsplit("/", 1)[-1]
        return name if name in _REFS else "object"
    if "anyOf" in schema:
        return " | ".join(_type(s) for s in schema["anyOf"])
    kind = schema.get("type")
    if kind == "array":
        return f"list[{_type(schema.get('items', {}))}]"
    if kind == "object":
        return f"dict[str, {_type(schema.get('additionalProperties', {'type': 'string'}))}]"
    return _TYPES.get(str(kind), "object")


def _fields(schema: Schema) -> list[tuple[str, str, bool]]:
    required = set(schema.get("required", []))
    props: Schema = schema.get("properties", {})
    return [(k, _type(v), k in required) for k, v in props.items()]


def line(spec: ToolSpec) -> str:
    """`group.func(a: str, b: int = None) -> {x: str}` and what the tool does."""
    group, _, func = spec.name.partition(".")
    args = ", ".join(
        f"{n}: {t}" if req else f"{n}: {t} = None"
        for n, t, req in _fields(spec.input_model.model_json_schema())
    )
    if spec.kind is ToolKind.REQUEST:
        shape = "ApprovalRequired (nothing is sent; a person approves later)"
    else:
        shape = (
            "{"
            + ", ".join(f"{n}: {t}" for n, t, _ in _fields(spec.output_model.model_json_schema()))
            + "}"
        )
    return f"- {group}.{func}({args}) -> {shape}: {spec.description}."


def sdk_reference(tools: tuple[str, ...]) -> str:
    """The reference for exactly the tools a skill may call."""
    lines = [line(CATALOG[t]) for t in tools if t in CATALOG]
    return "\n".join([HEADER, *lines])
