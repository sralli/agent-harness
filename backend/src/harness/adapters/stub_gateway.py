"""Stub tool door: handles artifacts.save only, with a stable key so retries never duplicate."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from harness.domain.context import StepContext
from harness.domain.records import ArtifactRecord
from harness.domain.results import ToolResult
from harness.domain.tools import CATALOG, SaveArtifactIn
from harness.ports import ArtifactStore


def call_key(ctx: StepContext, tool: str, args: dict[str, Any]) -> str:  # Any: JSON args
    canonical = json.dumps(args, sort_keys=True, separators=(",", ":"))
    raw = f"{ctx.run_id}|{ctx.step_id}|{tool}|{canonical}"
    return hashlib.sha256(raw.encode()).hexdigest()


class StubGateway:
    def __init__(self, artifacts: ArtifactStore) -> None:
        self._artifacts = artifacts

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        spec = CATALOG.get(tool)
        if spec is None or ctx.agent not in spec.agents:
            return ToolResult(tool=tool, ok=False, error="permission denied")
        if tool != "artifacts.save":
            return ToolResult(tool=tool, ok=False, error="not implemented in the spine")
        body = SaveArtifactIn.model_validate(args)
        record = ArtifactRecord(
            artifact_id="art_" + call_key(ctx, tool, args)[:16],
            version=1,
            kind=body.kind,
            user_id=ctx.user_id,
            content=body.content,
            content_hash=hashlib.sha256(body.content.encode()).hexdigest(),
            inputs=body.inputs,
        )
        await self._artifacts.save(record)  # same key twice is a no-op
        return ToolResult(
            tool=tool, ok=True, data={"artifact_id": record.artifact_id, "version": 1}
        )
