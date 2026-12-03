"""Stub tool door: handles artifacts.save only. WP04 replaces it with the real door.

It already shows the contract: permission check (agent list, step tool view, read-only), reuse
of a logged result for the same call key, and one ToolCallRecord per call.
"""

from __future__ import annotations

import hashlib
from typing import Any

from pydantic import ValidationError

from harness.domain.context import StepContext
from harness.domain.keys import stable_hash, tool_call_key
from harness.domain.records import ArtifactRecord, ToolCallRecord
from harness.domain.results import HarnessEvent, ToolResult
from harness.domain.tools import CATALOG, SaveArtifactIn
from harness.domain.types import EventKind, ToolKind, ToolOutcome
from harness.ports import ArtifactStore, Clock, EventSink, ToolCallLog

_READ_ONLY_KINDS = (ToolKind.READ, ToolKind.PURE_HELPER)


class StubGateway:
    def __init__(
        self, artifacts: ArtifactStore, log: ToolCallLog, clock: Clock, events: EventSink
    ) -> None:
        self._artifacts = artifacts
        self._log = log
        self._clock = clock
        self._events = events

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        key = tool_call_key(ctx, tool, args)
        logged = await self._log.get(ctx.user_id, key)
        if logged is not None:  # same call key: the answer already exists, do not run again
            return ToolResult(
                tool=tool,
                outcome=logged.outcome,
                call_key=key,
                data=logged.result,
                error=logged.error,
            )
        result = await self._run(ctx, tool, args, key)
        await self._log.put(
            ToolCallRecord(
                call_key=key,
                run_id=ctx.run_id,
                step_id=ctx.step_id,
                user_id=ctx.user_id,
                tool=tool,
                args_hash=stable_hash(args),
                outcome=result.outcome,
                result=result.data,
                attempt=ctx.attempt,
                position=ctx.call_site.position if ctx.call_site else None,
                code_hash=ctx.call_site.code_hash if ctx.call_site else None,
                error=result.error,
                created_at=self._clock.now(),
            )
        )
        return result

    async def _run(self, ctx: StepContext, tool: str, args: dict[str, Any], key: str) -> ToolResult:
        spec = CATALOG.get(tool)
        if (
            spec is None
            or ctx.agent not in spec.agents
            or (ctx.allowed_tools is not None and tool not in ctx.allowed_tools)
            or (ctx.read_only and spec.kind not in _READ_ONLY_KINDS)
        ):
            return _fail(tool, key, ToolOutcome.DENIED, "permission denied")
        if tool != "artifacts.save":
            return _fail(tool, key, ToolOutcome.FAILED, "not implemented in the spine")
        try:
            body = SaveArtifactIn.model_validate(args)
        except ValidationError as exc:
            return _fail(tool, key, ToolOutcome.FAILED, f"bad input: {exc.error_count()} errors")
        record = ArtifactRecord(
            artifact_id="art_" + key[:16],
            version=1,
            kind=body.kind,
            user_id=ctx.user_id,
            content=body.content,
            content_hash=hashlib.sha256(body.content.encode()).hexdigest(),
            inputs=body.inputs,
            created_at=self._clock.now(),
        )
        await self._artifacts.save(record)  # same key twice is a no-op
        await self._events.emit(
            HarnessEvent(
                kind=EventKind.ARTIFACT_SAVED,
                user_id=ctx.user_id,
                run_id=ctx.run_id,
                thread_id=ctx.thread_id,
                at=self._clock.now(),
                payload={"artifact_id": record.artifact_id, "version": record.version},
            )
        )
        return ToolResult(
            tool=tool,
            outcome=ToolOutcome.OK,
            call_key=key,
            data={"artifact_id": record.artifact_id, "version": 1},
        )


def _fail(tool: str, key: str, outcome: ToolOutcome, error: str) -> ToolResult:
    return ToolResult(tool=tool, outcome=outcome, call_key=key, error=error)
