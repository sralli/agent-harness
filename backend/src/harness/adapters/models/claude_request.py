"""The messages Claude is sent, with the prompt-cache breakpoints in them.

Caching is a prefix match over tools, then system, then messages, with at most four breakpoints.
Every request here uses at most three:

1. the end of the system text (the tools render before it, so one marker covers both),
2. the end of the stable first user message (tool mode: skill, params, request, inputs, script),
3. the last block of the conversation (tool mode only). It moves forward each turn, so the turn
   before it is a cached prefix the next request reads instead of writing again.

Tool mode is an append-only conversation: each earlier call is an assistant `tool_use` plus a user
`tool_result`, in order, with JSON written the same way every turn (sorted keys), so the prefix is
byte-identical from one turn to the next until the harness compacts it.
"""

from __future__ import annotations

import json
from typing import Any, cast

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from harness.adapters.models.claude_tools import ToolDef, wire_name
from harness.domain.results import ContextView, ModelInputs

EPHEMERAL = {"type": "ephemeral"}
# Facts that change from turn to turn or only exist for the summary request. They are rendered
# after the stable block, never inside it.
_VOLATILE = frozenset({"history", "finish_rejected", "template", "summary_so_far", "summarize"})
_TRIM_KEYS = ("tool", "args_summary", "outcome", "preview", "trimmed", "note")
type Block = dict[str, Any]  # Any: one Anthropic content block


def content(blocks: list[Block]) -> list[str | dict[Any, Any]]:  # Any: LangChain's block type
    return [*blocks]


def canonical(value: object) -> Any:  # noqa: ANN401  # Any: JSON, rebuilt with sorted keys
    return json.loads(json.dumps(value, sort_keys=True, default=str))


def text_block(text: str, cached: bool = False) -> Block:
    block: Block = {"type": "text", "text": text}
    if cached:
        block["cache_control"] = dict(EPHEMERAL)
    return block


def sorted_tools(defs: list[ToolDef]) -> list[ToolDef]:
    """Tool definitions in one fixed order: they render first, so a reorder misses the cache."""
    return [canonical(d) for d in sorted(defs, key=lambda d: str(d["name"]))]


def decision_messages(instructions: str, facts_json: str) -> list[BaseMessage]:
    """Every purpose but tool mode: cached system text, then the facts."""
    return [
        SystemMessage(content([text_block(instructions, cached=True)])),
        HumanMessage(facts_json),
    ]


def result_text(row: dict[str, Any]) -> str:  # Any: one JSON history row
    """The tool_result content: the data, or the stub a trimmed row was cut down to."""
    if row.get("trimmed"):
        body: dict[str, Any] = {k: row.get(k) for k in _TRIM_KEYS}  # Any: JSON
    else:
        body = {"outcome": row["outcome"], "data": row["data"], "error": row["error"]}
    return json.dumps(body, sort_keys=True, default=str)


def mark_tail(messages: list[BaseMessage]) -> None:
    """Put the moving breakpoint on the last block of the last message, if it has none."""
    last = messages[-1]
    if isinstance(last.content, str):
        last.content = content([text_block(last.content, cached=True)])
        return
    block = last.content[-1]
    if isinstance(block, dict) and "cache_control" not in block:
        block["cache_control"] = dict(EPHEMERAL)


def tool_messages(inputs: ModelInputs, closing: str) -> list[BaseMessage]:
    """The tool-mode conversation: system, the stable facts, then one exchange per call."""
    facts = inputs.facts
    stable = {k: v for k, v in facts.items() if k not in _VOLATILE}
    view = inputs.context or ContextView(history=list(facts.get("history", [])))
    first: list[Block] = [text_block(json.dumps(stable, sort_keys=True, default=str), cached=True)]
    if view.summary:
        first.append(text_block(f"Summary of your earlier calls on this step:\n{view.summary}"))
    messages: list[BaseMessage] = [
        SystemMessage(content([text_block(f"{inputs.instructions}\n\n{closing}", cached=True)])),
        HumanMessage(content(first)),
    ]
    for offset, row in enumerate(view.history):
        call_id = f"call_{view.first_position + offset}"
        call = {"name": wire_name(row["tool"]), "args": canonical(row["args"]), "id": call_id}
        messages.append(AIMessage("", tool_calls=[{**call, "type": "tool_call"}]))
        messages.append(ToolMessage(content([text_block(result_text(row))]), tool_call_id=call_id))
    if facts.get("finish_rejected"):  # after the history, so the stable block never changes
        messages.append(HumanMessage(content([text_block(str(facts["finish_rejected"]))])))
    mark_tail(messages)
    return messages


def summary_request(inputs: ModelInputs, closing: str) -> list[BaseMessage]:
    """The same conversation a tool turn sends, then one more user block asking for the summary."""
    span = inputs.facts["summarize"]
    ask = (
        f"Summarise your work on this step so far: calls {span['from'] + 1} to {span['through']}"
        " and any earlier summary above. The calls after those stay in view, so leave them out. "
        "Write plain text for your own later use. Keep ids, versions, numbers, decisions and what "
        "is still open. Do not call a tool."
    )
    return [*tool_messages(inputs, closing), HumanMessage(content([text_block(ask)]))]


def reply_text(content: object) -> str:
    """The text of a reply: a string, or the text blocks of a block list."""
    if isinstance(content, str):
        return content
    blocks = cast(list[object], content) if isinstance(content, list) else []
    return "".join(str(cast(Block, b).get("text", "")) for b in blocks if isinstance(b, dict))
