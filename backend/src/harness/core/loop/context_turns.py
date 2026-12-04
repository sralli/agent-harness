"""The I/O around `ContextWindow`: idle detection, the summary call, the tracker event.

One `ContextTurns` serves every step. Per step, `window` makes a `ContextWindow`; per turn,
`begin` returns the inputs for the model and `finish` records what the policy did once the model
call was real. A turn the model call log answered (a rerun after a crash) changes nothing: the
log hands back the recorded answer, so the window state stays where it was and nothing is
announced twice.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from harness.core.loop.context_policy import (
    Compaction,
    ContextSettings,
    ContextWindow,
    Plan,
    Row,
    tokens_of,
)
from harness.domain.context import StepContext
from harness.domain.decisions import SummarizeOut
from harness.domain.errors import EmptyModelReply
from harness.domain.results import ModelInputs
from harness.domain.types import EventKind, Purpose
from harness.ports import Clock, ModelCallStore, ModelPort

type Announce = Callable[[StepContext, EventKind, dict[str, Any]], Awaitable[None]]  # Any: JSON


@dataclass(frozen=True)
class Turn:
    """One model turn: what to send, the plan behind it and the call count it started from."""

    inputs: ModelInputs
    plan: Plan
    calls_before: int | None  # None: no call log, so every call counts as real


class ContextTurns:
    def __init__(
        self,
        settings: ContextSettings,
        model: ModelPort,
        clock: Clock | None = None,
        model_calls: ModelCallStore | None = None,
        announce: Announce | None = None,
    ) -> None:
        self._s = settings
        self._model = model
        self._clock = clock
        self._calls = model_calls
        self._announce = announce

    def window(self, facts: dict[str, Any], instructions: str) -> ContextWindow:  # Any: JSON
        stable = {k: v for k, v in facts.items() if k not in ("history",)}
        return ContextWindow(self._s, tokens_of(stable) + tokens_of(instructions))

    async def _activity(self, ctx: StepContext) -> tuple[int | None, bool]:
        """(calls recorded for this step, whether the last one is older than the idle limit)."""
        if self._calls is None:
            return None, False
        seen = await self._calls.activity(ctx.user_id, ctx.run_id, ctx.step_id)
        if seen.last_at is None or self._clock is None:
            return seen.calls, False
        gap = (self._clock.now() - seen.last_at).total_seconds()
        return seen.calls, gap > self._s.idle_seconds

    async def begin(
        self,
        window: ContextWindow,
        ctx: StepContext,
        facts: dict[str, Any],  # Any: JSON facts; `history` holds every row, whole
        instructions: str,
    ) -> Turn:
        rows: list[Row] = facts["history"]
        _, idle = await self._activity(ctx)
        plan = window.plan(rows, idle)
        if plan.wants_summary:
            plan = await self._summarize(window, ctx, facts, instructions, plan)
        calls, _ = await self._activity(ctx)  # after any summary call, which is a call too
        inputs = ModelInputs(facts=facts, instructions=instructions, context=plan.view)
        return Turn(inputs, plan, calls)

    async def _summarize(
        self,
        window: ContextWindow,
        ctx: StepContext,
        facts: dict[str, Any],  # Any: JSON facts
        instructions: str,
        plan: Plan,
    ) -> Plan:
        """One summary of every row but the last K, asked from the same system, tools and history
        the turn itself uses, so the provider's cached prefix serves it too."""
        rows: list[Row] = facts["history"]
        asked = {
            **facts,
            "template": "context_summary",
            "summary_so_far": plan.state.summary,
            "summarize": {"from": plan.state.folded, "through": window.through(rows)},
        }
        try:
            out = await self._model.decide(
                Purpose.SUMMARIZE,
                ModelInputs(facts=asked, instructions=instructions, context=plan.view),
                SummarizeOut,
                ctx,
            )
        except EmptyModelReply:  # the step goes on with the trimmed history
            return window.skip_summary(rows, plan)
        return window.fold(rows, plan, out.text)

    async def finish(self, window: ContextWindow, ctx: StepContext, turn: Turn) -> None:
        """Keep the plan and announce it, when the model call was real (not read from the log)."""
        calls, _ = await self._activity(ctx)
        if turn.calls_before is not None and calls == turn.calls_before:
            return
        window.commit(turn.plan)
        for done in turn.plan.compactions:
            await self._tell(ctx, done)

    async def _tell(self, ctx: StepContext, done: Compaction) -> None:
        if self._announce is None:
            return
        await self._announce(
            ctx,
            EventKind.CONTEXT_COMPACTED,
            {
                "step_id": ctx.step_id,
                "kind": done.kind,
                "before_tokens": done.before_tokens,
                "after_tokens": done.after_tokens,
            },
        )
