"""Build a deterministic, read-only sub-agent brief."""

import hashlib
import json

from harness_sdk import finish

READ_TOOLS = frozenset(
    {
        "docs.list",
        "docs.read",
        "products.search",
        "pages.fetch",
        "companies.resolve",
        "reviews.query",
        "keywords.query",
        "patents.search",
        "patents.fetch",
        "patents.family",
        "artifacts.get",
    }
)


def write_brief(
    goal: str, inputs: list[str], tools: list[str], output_fields: list[str]
) -> dict[str, object]:
    banned = sorted(set(tools) - READ_TOOLS)
    if banned:
        return {
            "status": "refused",
            "reason": f"tools not on the read-only list: {', '.join(banned)}",
        }
    brief: dict[str, object] = {
        "goal": goal.strip(),
        "inputs": sorted(inputs),
        "tools": sorted(set(tools)),
        "output_fields": list(output_fields),
        "read_only": True,
    }
    digest = hashlib.sha256(json.dumps(brief, sort_keys=True).encode()).hexdigest()
    return {"status": "ok", "brief": brief, "subtask_id": digest}


def result_text(res: dict[str, object]) -> str:
    return json.dumps(res, sort_keys=True)


def run(goal: str, inputs: list[str], tools: list[str], output_fields: list[str]) -> None:
    finish(result_text(write_brief(goal, inputs, tools, output_fields)))
