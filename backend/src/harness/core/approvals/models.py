"""Package-local models: what the person sees, and how a send attempt ended."""

from __future__ import annotations

from enum import StrEnum

from harness.domain.records import ApprovalRecord
from harness.domain.types import Frozen


class Decision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    EDIT = "edit"


class ApprovalInterrupt(Frozen):
    """The payload of the interrupt that pauses the run: the exact action to approve."""

    approval_id: str
    fingerprint: str
    action: dict[str, object]  # JSON: tool, recipient, packet, input versions


class DecisionResult(Frozen):
    """`approval` is the decided record. After an edit, `replacement` is the new pending request."""

    approval: ApprovalRecord
    replacement: ApprovalRecord | None = None


class SendState(StrEnum):
    SENT = "sent"
    BLOCKED = "blocked"  # not approved, or the packet is no longer current
    UNKNOWN = "unknown"  # an earlier attempt's outcome is unknown; shown to the person


class SendOutcome(Frozen):
    state: SendState
    send_key: str | None = None
    delivery_id: str | None = None
    reason: str | None = None
