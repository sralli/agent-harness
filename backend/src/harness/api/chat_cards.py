"""The cards a chat thread can be waiting on, as interrupts for the AG-UI stream."""

from __future__ import annotations

from typing import Any

from harness.api.agui.seams import PendingInterrupt
from harness.domain.records import ApprovalRecord

type Json = dict[str, Any]  # Any: card JSON


def question_card(
    run_id: str, interrupt_id: str, message: str, options: list[str]
) -> PendingInterrupt:
    field: Json = {"type": "string", "title": "Answer"}
    if options:
        field["enum"] = options
    schema: Json = {"type": "object", "properties": {"answer": field}, "required": ["answer"]}
    return PendingInterrupt(
        run_id=run_id,
        interrupt_id=interrupt_id,
        reason="question",
        message=message,
        payload={"response_schema": schema},
    )


def selection_card(run_id: str, candidates: list[str]) -> PendingInterrupt:
    schema: Json = {
        "type": "object",
        "properties": {
            "first": {"type": "string", "title": "First candidate", "enum": candidates},
            "second": {"type": "string", "title": "Second candidate", "enum": candidates},
        },
        "required": ["first"],
    }
    return PendingInterrupt(
        run_id=run_id,
        interrupt_id=f"select-{run_id}",
        reason="question",
        message="Which candidates should go to counsel? Only a person may choose.",
        payload={"response_schema": schema},
    )


def approval_card(record: ApprovalRecord) -> PendingInterrupt:
    return PendingInterrupt(
        run_id=record.run_id,
        interrupt_id=f"approval-{record.approval_id}",
        reason="approval",
        message=f"Send {record.packet_id} v{record.packet_version} to {record.recipient}?",
        payload={
            "approval_id": record.approval_id,
            "fingerprint": record.fingerprint,
            "tool": record.tool,
            "recipient": record.recipient,
            "packet_id": record.packet_id,
            "packet_version": record.packet_version,
            "args": {"packet": f"{record.packet_id}@{record.packet_version}"},
        },
    )
