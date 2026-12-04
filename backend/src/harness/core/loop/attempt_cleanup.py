"""What a rejected attempt leaves behind: superseded versions and cancelled approvals."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from harness.core.loop.run_results import SAVING_TOOLS, approvals_of
from harness.domain.context import StepContext
from harness.domain.results import CodeRunResult
from harness.domain.types import ToolOutcome, VersionRef
from harness.ports import ArtifactStore


class ApprovalCanceller(Protocol):
    async def cancel(self, user_id: UUID, approval_id: str) -> None: ...


SUPERSEDED = "superseded: written by an attempt the contract rejected"


class RejectedAttempts:
    """Marks a rejected attempt's work, so only the deciding run's output stays current.

    `before` is every (artifact id, version) that existed when the step began. A save that
    returned one of those was a no-op (same content), so it belongs to earlier work and stays.
    A version the deciding run holds as well (the same content saved again) stays too.
    """

    def __init__(self, artifacts: ArtifactStore, approvals: ApprovalCanceller | None) -> None:
        self._artifacts = artifacts
        self._approvals = approvals

    async def existing(self, ctx: StepContext) -> set[tuple[str, int]]:
        rows = await self._artifacts.list_for_user(ctx.user_id)
        return {(r.artifact_id, r.version) for r in rows}

    async def cancel_approvals(self, ctx: StepContext, out: CodeRunResult) -> None:
        """The rejected attempt asked the person to approve something: that ask is withdrawn."""
        if self._approvals is not None:
            for raised in approvals_of(out):
                await self._approvals.cancel(ctx.user_id, raised["approval"]["approval_id"])

    async def supersede(
        self,
        ctx: StepContext,
        rejected: list[CodeRunResult],
        deciding: CodeRunResult,
        before: set[tuple[str, int]],
    ) -> None:
        """Mark what rejected attempts saved, except what the deciding run also holds."""
        kept = set(await self._written(ctx, deciding)) | before
        for out in rejected:
            for artifact_id, version in await self._written(ctx, out):
                if (artifact_id, version) not in kept:
                    await self._artifacts.mark_stale(
                        ctx.user_id, VersionRef(id=artifact_id, version=version), SUPERSEDED
                    )
                    kept.add((artifact_id, version))

    async def _written(self, ctx: StepContext, out: CodeRunResult) -> list[tuple[str, int]]:
        found: dict[tuple[str, int], None] = {}
        for call in out.calls:
            data = call.result.data
            if call.tool not in SAVING_TOOLS or call.result.outcome is not ToolOutcome.OK:
                continue
            if "artifact_id" in data and "version" in data:
                found[(str(data["artifact_id"]), int(data["version"]))] = None
            elif "form_id" in data:  # forms.fill names the form; its saved version is the latest
                row = await self._artifacts.get(ctx.user_id, str(data["form_id"]))
                if row is not None:
                    found[(row.artifact_id, row.version)] = None
        return list(found)
