"""scope-research: segment, geography and boundary, with questions only for what is missing."""

import json
import re
from typing import Any

from harness_sdk import artifacts, docs, finish

QUESTIONS = {
    "segment": "Which customer segment is this research for?",
    "geography": "Which countries or regions are in scope?",
    "boundary": "What problem defines the research boundary (what counts as a competitor)?",
}
REQUEST = re.compile(
    r"\bfor\s+(?P<segment>[^.,;?]+?)\s+in\s+(?:the\s+)?(?P<geography>[A-Z][^.,;?]*)"
)


def _line(text: str, label: str) -> str | None:
    found = re.search(rf"^{label}:\s*(.+)$", text, flags=re.MULTILINE)
    return found.group(1).strip() if found else None


def _known(value: str) -> dict[str, object]:
    return {"state": "known", "value": value}


def stated(overview: str) -> dict[str, str | None]:
    """What the venture overview states for each field."""
    market = _line(overview, "Market")
    segment = geography = None
    if market:
        parts = re.match(r"(.+?)\s+in the\s+([^.]+)", market)
        if parts:
            segment = parts.group(1).strip()
            geography = re.sub(r"\bthe\s+", "", parts.group(2)).replace(" and ", ", ")
    return {"segment": segment, "geography": geography, "boundary": _line(overview, "Problem")}


def build_scope(
    overview: str, request: str = "", answers: list[dict[str, str]] | None = None
) -> dict[str, Any]:  # Any: JSON scope
    """A field comes from the overview, then from what the request says outright
    ("... for <segment> in <geography>"), then from the person's answer to its question."""
    values = stated(overview)
    said = REQUEST.search(request)
    for name in ("segment", "geography"):
        if not values[name] and said:
            values[name] = said.group(name).strip()
    for name, question in QUESTIONS.items():
        reply = next(
            (a["answer"] for a in reversed(answers or []) if a["question"] == question), ""
        )
        if not values[name] and reply.strip():
            values[name] = reply.strip()
    scope: dict[str, Any] = {
        name: _known(v) if v else {"state": "unknown"} for name, v in values.items()
    }
    scope["questions"] = [QUESTIONS[name] for name, v in values.items() if not v]
    return scope


def main() -> None:
    params: dict[str, Any] = globals().get("PARAMS") or {}
    scope = build_scope(
        docs.read("venture/overview")["text"], params.get("request", ""), params.get("answers")
    )
    ref = artifacts.save(kind="research-scope", content=json.dumps(scope, sort_keys=True))
    result: dict[str, Any] = {"artifact": f"{ref['artifact_id']}@{ref['version']}", **scope}
    questions: list[str] = scope["questions"]
    if questions:  # one question at a time; the loop asks it and runs this skill again
        result = {"question": questions[0], "options": [], **result}
    finish(json.dumps(result))


if __name__ == "__main__":
    main()
