"""The tool door. One class implements ToolPort; every call passes the same steps in order."""

from __future__ import annotations

import asyncio
import hashlib
from typing import Any

from pydantic import ValidationError

from harness.core.gateway.budget import CallBudget
from harness.core.gateway.handlers import ApprovalRaiser, ToolHandler
from harness.core.gateway.lineage import SAVES, RunLineage
from harness.domain.context import StepContext
from harness.domain.errors import NotFound, ToolFailure, ToolTimeout
from harness.domain.keys import stable_hash, tool_call_key
from harness.domain.labels import args_summary
from harness.domain.records import SourceRecord, ToolCallRecord
from harness.domain.results import ToolResult
from harness.domain.tools import CATALOG, OPEN_WRITES, PageOut, ToolSpec
from harness.domain.types import FetchStatus, Known, ToolKind, ToolOutcome, VersionRef
from harness.ports import AgentRegistry, Clock, SourceStore, ToolCallLog

_READ_ONLY_KINDS = (ToolKind.READ, ToolKind.PURE_HELPER)
_OWN_STORE_READS = frozenset({"artifacts.get"})  # a step may have just saved a newer version
_REUSABLE = (ToolOutcome.OK, ToolOutcome.FAILED)  # a failed fetch is also asked once per run


class RetryPolicy:
    def __init__(self, max_retries: int = 2, timeout_seconds: float = 10.0) -> None:
        self.max_retries = max_retries
        self.timeout_seconds = timeout_seconds


class Gateway:
    """permission -> call key -> reuse -> budget -> timeout -> safe retry -> log -> data."""

    def __init__(
        self,
        handlers: dict[str, ToolHandler],
        log: ToolCallLog,
        budget: CallBudget,
        sources: SourceStore,
        clock: Clock,
        policy: RetryPolicy | None = None,
        approvals: ApprovalRaiser | None = None,
        *,
        agents: AgentRegistry,
    ) -> None:
        self._handlers = handlers
        self._log = log
        self._budget = budget
        self._sources = sources
        self._clock = clock
        self._policy = policy or RetryPolicy()
        self._approvals = approvals
        self._agents = agents
        self._seeded: set[str] = set()
        self._lineage = RunLineage(log)

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        result = await self._call(ctx, tool, args)
        self._lineage.note(ctx, args, result)
        return result

    async def _call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        key = tool_call_key(ctx, tool, args)
        spec = CATALOG.get(tool)
        denial = self._denial(ctx, tool, spec)
        if denial is not None or spec is None:
            return await self._finish(ctx, key, tool, args, 0, ToolOutcome.DENIED, {}, denial)
        logged = await self._log.get(ctx.user_id, key)
        if logged is not None:  # same key: the answer exists, nothing runs, nothing is charged
            return ToolResult(
                tool=tool,
                outcome=logged.outcome,
                call_key=key,
                data=logged.result,
                error=logged.error,
            )
        earlier = await self._earlier_read(ctx, spec, args)
        if earlier is not None:  # a read some step of this run already made: nothing runs again
            return ToolResult(
                tool=tool,
                outcome=earlier.outcome,
                call_key=earlier.call_key,  # the first call's key, so the trace shows it once
                data=earlier.result,
                error=earlier.error,
            )
        if spec.name in SAVES and ctx.auto_lineage:  # the handler saves with what the run read
            ctx = ctx.model_copy(update={"lineage": await self._lineage.for_save(ctx, args)})
        return await self._execute(ctx, spec, key, args)

    async def _earlier_read(
        self, ctx: StepContext, spec: ToolSpec, args: dict[str, Any]
    ) -> ToolCallRecord | None:
        """The first logged answer to this read in this run, from any step. Writes, sends and
        approvals keep their per-step keys; another run or another user never matches."""
        if spec.kind is not ToolKind.READ or spec.name in _OWN_STORE_READS:
            return None
        digest = stable_hash(args)
        for row in await self._log.list_for_run(ctx.user_id, ctx.run_id):
            if row.tool == spec.name and row.args_hash == digest and row.outcome in _REUSABLE:
                return row
        return None

    def _granted(self, agent: str, spec: ToolSpec) -> bool:
        """The agent's own manifest lists the tool, and a tool that writes or sends is also one
        the catalog allows that agent (so a manifest cannot grant itself the send tool)."""
        try:
            listed = spec.name in self._agents.get(agent).tools
        except NotFound:
            return False
        if spec.kind in _READ_ONLY_KINDS or spec.name in OPEN_WRITES:
            return listed
        return listed and agent in spec.agents

    def _denial(self, ctx: StepContext, tool: str, spec: ToolSpec | None) -> str | None:
        if spec is None:
            return f"permission denied: unknown tool {tool}"
        if not self._granted(ctx.agent, spec):
            return f"permission denied: agent {ctx.agent} may not use {tool}"
        if ctx.allowed_tools is not None and tool not in ctx.allowed_tools:
            return f"permission denied: {tool} is not in this step's tool list"
        if ctx.read_only and spec.kind not in _READ_ONLY_KINDS:
            return f"permission denied: {tool} writes, and this step is read-only"
        return None

    async def _execute(
        self, ctx: StepContext, spec: ToolSpec, key: str, args: dict[str, Any]
    ) -> ToolResult:
        tool = spec.name
        try:
            valid = spec.input_model.model_validate(args).model_dump(mode="json")
        except ValidationError as exc:
            msg = f"bad input: {exc.error_count()} errors"
            return await self._finish(ctx, key, tool, args, 0, ToolOutcome.FAILED, {}, msg)
        if spec.kind is ToolKind.REQUEST:  # sends are requests only; a person decides
            return await self._request(ctx, key, tool, args, valid)
        handler = self._handlers.get(tool)
        if handler is None:
            msg = f"no handler registered for {tool}"
            return await self._finish(ctx, key, tool, args, 0, ToolOutcome.FAILED, {}, msg)
        max_attempts = 1 + (self._policy.max_retries if spec.safe_to_repeat else 0)
        outcome, data, error = ToolOutcome.FAILED, {}, None
        attempt = 0
        while attempt < max_attempts:
            await self._seed_budget(ctx)
            if not self._budget.try_charge(ctx.run_id):
                msg = "call budget exhausted; the run stops as partial with saved work kept"
                return await self._finish(
                    ctx, key, tool, args, attempt, ToolOutcome.BUDGET_EXHAUSTED, data, msg
                )
            attempt += 1
            outcome, data, error = await self._attempt(ctx, spec, handler, valid)
            if outcome is ToolOutcome.OK or (
                outcome is ToolOutcome.FAILED and not spec.safe_to_repeat
            ):
                break
        if outcome is ToolOutcome.OK:
            await self._snapshot_source(ctx, spec, valid, data)
        elif outcome is ToolOutcome.TIMEOUT:
            if spec.safe_to_repeat:
                error = f"partial: timed out after {attempt} attempts"
            else:  # it may have happened: never retried, never assumed
                outcome, error = ToolOutcome.UNKNOWN, "timed out; it may or may not have happened"
        return await self._finish(ctx, key, tool, args, attempt, outcome, data, error)

    async def _request(
        self, ctx: StepContext, key: str, tool: str, args: dict[str, Any], valid: dict[str, Any]
    ) -> ToolResult:
        """The request passed the door: raise the approval for this exact action, send nothing."""
        if self._approvals is None:
            msg = "approval required before this can run"
            return await self._finish(
                ctx, key, tool, args, 0, ToolOutcome.APPROVAL_REQUIRED, {}, msg
            )
        packet = VersionRef(id=str(valid["packet_id"]), version=int(valid["version"]))
        try:
            data = await self._approvals.raise_send(ctx, str(valid["recipient"]), packet)
        except ToolFailure as exc:
            return await self._finish(ctx, key, tool, args, 0, ToolOutcome.FAILED, {}, str(exc))
        msg = "approval required before this can run"
        return await self._finish(ctx, key, tool, args, 0, ToolOutcome.APPROVAL_REQUIRED, data, msg)

    async def _seed_budget(self, ctx: StepContext) -> None:
        """After a restart the budget starts from the attempts already logged for the run."""
        if ctx.run_id in self._seeded:
            return
        rows = await self._log.list_for_run(ctx.user_id, ctx.run_id)
        self._budget.seed(ctx.run_id, sum(r.attempt for r in rows))
        self._seeded.add(ctx.run_id)

    async def _attempt(
        self, ctx: StepContext, spec: ToolSpec, handler: ToolHandler, args: dict[str, Any]
    ) -> tuple[ToolOutcome, dict[str, Any], str | None]:
        try:
            raw = await asyncio.wait_for(handler(ctx, args), self._policy.timeout_seconds)
            out = spec.output_model.model_validate(raw).model_dump(mode="json")
        except (TimeoutError, ToolTimeout) as exc:
            return ToolOutcome.TIMEOUT, {}, str(exc) or "timeout"
        except ToolFailure as exc:
            return ToolOutcome.FAILED, {}, str(exc) or "tool failed"
        except ValidationError as exc:
            return ToolOutcome.FAILED, {}, f"bad output: {exc.error_count()} errors"
        return ToolOutcome.OK, out, None

    async def _snapshot_source(
        self, ctx: StepContext, spec: ToolSpec, args: dict[str, Any], data: dict[str, Any]
    ) -> None:
        if spec.name != "pages.fetch":
            return
        page = PageOut.model_validate(data)
        now = self._clock.now()
        await self._sources.put_source(
            SourceRecord(
                source_id=page.source_id,
                user_id=ctx.user_id,
                url=str(args["url"]),
                content_hash=hashlib.sha256(page.text.encode()).hexdigest(),
                fetch_status=FetchStatus.OK,
                fetched_at=Known(value=now),
            )
        )

    async def _finish(
        self,
        ctx: StepContext,
        key: str,
        tool: str,
        args: dict[str, Any],
        charged: int,  # real attempts charged to the budget; 0 when nothing ran
        outcome: ToolOutcome,
        data: dict[str, Any],
        error: str | None,
    ) -> ToolResult:
        await self._log.put(
            ToolCallRecord(
                call_key=key,
                run_id=ctx.run_id,
                step_id=ctx.step_id,
                user_id=ctx.user_id,
                tool=tool,
                args_hash=stable_hash(args),
                args_summary=args_summary(args),
                outcome=outcome,
                result=data,
                attempt=charged,
                position=ctx.call_site.position if ctx.call_site else None,
                code_hash=ctx.call_site.code_hash if ctx.call_site else None,
                error=error,
                created_at=self._clock.now(),
            )
        )
        return ToolResult(tool=tool, outcome=outcome, call_key=key, data=data, error=error)
