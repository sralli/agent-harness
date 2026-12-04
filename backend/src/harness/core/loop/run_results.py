"""What a finished code run says: artifacts saved, approvals and the question it raised."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

from harness.domain.results import CodeRunResult
from harness.domain.types import ToolOutcome

SAVING_TOOLS = ("artifacts.save", "packets.build", "forms.fill")


def refs_of(result: CodeRunResult) -> list[str]:
    """The versions the run's saving tools wrote. A read (`artifacts.get`) saves nothing."""
    out: list[str] = []
    for call in result.calls:
        data = call.result.data
        if call.tool not in SAVING_TOOLS or call.result.outcome is not ToolOutcome.OK:
            continue
        if "artifact_id" in data and "version" in data:
            out.append(f"{data['artifact_id']}@{int(data['version'])}")
    return out


def approvals_of(result: CodeRunResult) -> list[dict[str, Any]]:  # Any: JSON
    """Approvals the tool door raised during this run, once each, oldest first."""
    seen: dict[str, dict[str, Any]] = {}  # Any: JSON
    for call in result.calls:
        data = call.result.data
        if call.result.outcome is ToolOutcome.APPROVAL_REQUIRED and "approval_id" in data:
            seen.setdefault(str(data["approval_id"]), data)
    return [
        {
            "question": f"Approve sending {d['packet']} to {d['recipient']}?",
            "options": ["approve", "reject"],
            "approval": {k: str(d[k]) for k in ("approval_id", "fingerprint", "packet")},
        }
        for d in seen.values()
    ]


class _Ask(BaseModel):
    question: str
    options: list[str] = []  # noqa: RUF012


def question_of(result: str | None) -> dict[str, Any] | None:  # Any: JSON question
    """A skill that needs the user answers `{"question": ..., "options": [...]}`."""
    if not result:
        return None
    try:
        ask = _Ask.model_validate_json(result)
    except ValueError:
        return None
    return {"question": ask.question, "options": ask.options}


def asks_person(out: CodeRunResult, answered: set[str]) -> bool:
    """The run stopped to ask a new question or to raise an approval: it is not a failed run."""
    question = question_of(out.result)
    new_question = question is not None and question["question"] not in answered
    return new_question or bool(approvals_of(out))


def bind_params(code: str, params: dict[str, Any] | None) -> str:  # Any: JSON handed to the code
    """Data, not code: PARAMS is one JSON string literal, escaped by repr."""
    if params is None:
        return code
    return f"import json as _json\nPARAMS = _json.loads({json.dumps(params)!r})\n{code}"
