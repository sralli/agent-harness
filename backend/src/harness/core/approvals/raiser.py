"""The tool door's approval hook: turns a passed `packets.request_send` into a pending approval."""

from __future__ import annotations

from typing import Any

from harness.core.approvals.service import ApprovalService
from harness.domain.context import StepContext
from harness.domain.errors import ToolFailure
from harness.domain.tools import ApprovalRequiredOut
from harness.domain.types import ArtifactStatus, VersionRef
from harness.ports import ArtifactStore


class SendApprovalRaiser:
    def __init__(self, service: ApprovalService, artifacts: ArtifactStore) -> None:
        self._service = service
        self._artifacts = artifacts

    async def raise_send(
        self, ctx: StepContext, recipient: str, packet: VersionRef
    ) -> dict[str, Any]:  # Any: JSON payload of the tool result
        row = await self._artifacts.get(ctx.user_id, packet.id, packet.version)
        if row is None:
            raise ToolFailure(f"packet {packet} does not exist")
        if row.status is ArtifactStatus.STALE:
            raise ToolFailure(f"packet {packet} is stale; request the current version")
        versioned = [i for i in row.inputs if isinstance(i, VersionRef)]  # entities have no version
        record = await self._service.request_send(ctx, recipient, packet, versioned)
        out = ApprovalRequiredOut(
            status="approval_required",
            approval_id=record.approval_id,
            fingerprint=record.fingerprint,
            recipient=recipient,
            packet=str(packet),
        )
        return out.model_dump()
