"""REF14: the policy inside ToolTurnRunner: trim, idle compaction after a pause, the summary."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel
from tests.support import make_ctx

from harness.adapters.memory import MemoryModelCallStore
from harness.adapters.models.fake_rules import register_fake_rules
from harness.core.loop.context_policy import ContextSettings
from harness.core.loop.context_turns import ContextTurns
from harness.core.loop.tool_turns import ToolTurnRunner
from harness.core.models import FakeEngine, ModelSwitch, RuleRegistry
from harness.domain.context import StepContext
from harness.domain.keys import model_call_key
from harness.domain.results import Limits, ModelInputs, ToolResult
from harness.domain.types import CodeRunStatus, EventKind, Purpose, ToolOutcome

START = datetime(2026, 1, 1, tzinfo=UTC)
BLOB = 4_000  # characters of data per tool result: about 1,000 tokens


class Clock:
    def __init__(self) -> None:
        self.t = START

    def now(self) -> datetime:
        return self.t


class Door:
    """Answers every call with a big result; `pause_after` call number n takes `pause` seconds."""

    def __init__(self, clock: Clock, pause_after: int = -1, pause: int = 0) -> None:
        self.clock, self.pause_after, self.pause, self.n = clock, pause_after, pause, 0

    async def call(self, ctx: StepContext, tool: str, args: dict[str, Any]) -> ToolResult:
        self.n += 1
        if self.n - 1 == self.pause_after:
            self.clock.t += timedelta(seconds=self.pause)
        return ToolResult(
            tool=tool,
            outcome=ToolOutcome.OK,
            call_key=f"k{self.n}",
            data={"text": "x" * BLOB, "n": self.n},
            error=None,
        )


class Caller:
    """Tool mode's model: `calls` tool calls, then finish. Remembers what each turn was shown.
    `crash_at` raises on that turn, as a process dying between two model calls would."""

    def __init__(self, calls: int, crash_at: int | None = None) -> None:
        self.calls, self.crash_at = calls, crash_at
        self.seen: list[ModelInputs] = []
        self.summaries: list[ModelInputs] = []

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        turn = len(inputs.facts["history"])
        if purpose is Purpose.SUMMARIZE:
            self.summaries.append(inputs)
            return await Summaries.decide(purpose, inputs, schema, ctx)
        self.seen.append(inputs)
        if self.crash_at == turn:
            raise RuntimeError("process died")
        if turn >= self.calls:
            return schema.model_validate({"action": {"kind": "finish", "result": "done"}})
        action = {"kind": "call_tool", "tool": "docs.read", "args": {"doc": f"d{turn}"}}
        return schema.model_validate({"action": action})


_registry = RuleRegistry()
register_fake_rules(_registry)
Summaries = FakeEngine(_registry)  # the fake model's own rule writes the summary


class Rig:
    def __init__(self, caller: Caller, settings: ContextSettings, door: Door, clock: Clock) -> None:
        self.clock, self.store = clock, MemoryModelCallStore()
        self.events: list[tuple[EventKind, dict[str, Any]]] = []
        switch = ModelSwitch(caller, self.store, clock, "fake", lambda _p: "fake")
        self.caller, self.door = caller, door
        context = ContextTurns(settings, switch, clock, self.store, self.announce)
        self.runner = ToolTurnRunner(switch, door, context)

    async def announce(self, ctx: StepContext, kind: EventKind, payload: dict[str, Any]) -> None:
        self.events.append((kind, payload))

    async def run(self) -> Any:
        return await self.runner.run(make_ctx(), "", [], Limits(max_sdk_calls=50), ("docs.read",))


SETTINGS = ContextSettings(
    trim_tokens=5_000, keep_recent=2, min_trim_tokens=2_000, idle_seconds=300
)


def stubs(inputs: ModelInputs) -> list[bool]:
    assert inputs.context is not None
    return [bool(r.get("trimmed")) for r in inputs.context.history]


async def test_trimming_runs_once_past_the_threshold_and_the_facts_stay_whole() -> None:
    clock = Clock()
    rig = Rig(Caller(7), SETTINGS, Door(clock), clock)
    out = await rig.run()
    assert out.status is CodeRunStatus.OK and len(out.calls) == 7
    kinds = [payload["kind"] for _, payload in rig.events]
    assert kinds == ["trim"]  # one batch in seven turns, not one per turn past the threshold
    event = rig.events[0][1]
    assert event["step_id"] == "r1-s0" and event["after_tokens"] < event["before_tokens"]
    assert all(k is EventKind.CONTEXT_COMPACTED for k, _ in rig.events)
    shown = rig.caller.seen
    assert not any(any(stubs(shown[i])) for i in range(4))  # not yet
    last = shown[-1]
    assert stubs(last) == [True] * 3 + [False] * 4  # one batch at turn 5, never rewritten after
    assert last.facts["history"][0]["data"]["text"] == "x" * BLOB  # the model call log keeps all
    assert last.facts["skill"] is None and "script" in last.facts  # stable facts untouched


async def test_a_pause_longer_than_the_cache_lifetime_compacts_before_the_next_call() -> None:
    clock = Clock()
    settings = ContextSettings(trim_tokens=10**9, keep_recent=2, idle_seconds=300)  # never by size
    rig = Rig(Caller(6), settings, Door(clock, pause_after=3, pause=301), clock)
    await rig.run()
    assert [p["kind"] for _, p in rig.events] == ["idle"]
    shown = rig.caller.seen
    assert not any(any(stubs(s)) for s in shown[:4])  # before the pause: nothing trimmed
    assert stubs(shown[4]) == [True, True, False, False]  # first turn after the pause


async def test_a_pause_shorter_than_the_cache_lifetime_changes_nothing() -> None:
    clock = Clock()
    settings = ContextSettings(trim_tokens=10**9, keep_recent=2, idle_seconds=300)
    rig = Rig(Caller(6), settings, Door(clock, pause_after=3, pause=299), clock)
    await rig.run()
    assert rig.events == []


async def test_a_crash_resume_after_a_long_gap_compacts_once_and_never_asks_again() -> None:
    clock = Clock()
    settings = ContextSettings(trim_tokens=10**9, keep_recent=2, idle_seconds=300)
    first = Rig(Caller(8, crash_at=5), settings, Door(clock), clock)
    with contextlib.suppress(RuntimeError):
        await first.run()
    clock.t += timedelta(minutes=30)  # the restart
    resumed = Rig(Caller(8), settings, Door(clock), clock)
    resumed.store = first.store
    switch = ModelSwitch(resumed.caller, first.store, clock, "fake", lambda _p: "fake")
    context = ContextTurns(settings, switch, clock, first.store, resumed.announce)
    out = await ToolTurnRunner(switch, resumed.door, context).run(
        make_ctx(), "", [], Limits(max_sdk_calls=50), ("docs.read",)
    )
    assert out.status is CodeRunStatus.OK
    # turns 0 to 4 came from the log (no model call); turn 5 onward asked the model
    assert [len(i.facts["history"]) for i in resumed.caller.seen][0] == 5
    assert [p["kind"] for _, p in resumed.events] == ["idle"]  # one event, on the real call only
    assert stubs(resumed.caller.seen[0])[:3] == [True, True, True]
    done = await ToolTurnRunner(switch, resumed.door, context).run(
        make_ctx(), "", [], Limits(max_sdk_calls=50), ("docs.read",)
    )
    assert done.status is CodeRunStatus.OK and len(resumed.events) == 1  # all answered from the log


async def test_the_compaction_view_is_not_part_of_the_reuse_key() -> None:
    clock = Clock()
    rig = Rig(Caller(7), SETTINGS, Door(clock), clock)
    await rig.run()
    seen = rig.caller.seen[-1]
    assert any(stubs(seen))
    bare = ModelInputs(facts=seen.facts, instructions=seen.instructions)
    ctx = make_ctx()
    key = model_call_key(ctx, Purpose.TOOL_CALL, seen)
    assert key == model_call_key(ctx, Purpose.TOOL_CALL, bare)
    assert await rig.store.get(ctx.user_id, key) is not None


async def test_over_the_summary_threshold_one_summary_replaces_the_older_history() -> None:
    clock = Clock()
    settings = ContextSettings(
        trim_tokens=10**9, keep_recent=2, min_trim_tokens=1, summary_tokens=3_000
    )
    rig = Rig(Caller(7), settings, Door(clock), clock)
    out = await rig.run()
    assert out.status is CodeRunStatus.OK
    assert [p["kind"] for _, p in rig.events if p["kind"] == "summary"] == ["summary"] * len(
        rig.caller.summaries
    )
    assert rig.caller.summaries, "no summary was asked for"
    ask = rig.caller.summaries[0]
    assert ask.facts["template"] == "context_summary" and ask.instructions
    assert ask.facts["tools"] == rig.caller.seen[0].facts["tools"]  # same tools as the tool turns
    after = [s for s in rig.caller.seen if s.context and s.context.summary]
    assert after, "the turns after the summary carried it"
    shown = after[0].context
    assert (
        shown is not None
        and len(shown.history) <= 2
        and "docs.read(doc=d0): ok" in (shown.summary or "")
    )
    # the summary is in the model call log, keyed like any call, so a replay reuses it
    records = [r for r in rig.store._rows.values() if r.purpose == "summarize"]  # pyright: ignore
    assert records and records[0].output["text"] == shown.summary
    summary_events = [p for k, p in rig.events if p["kind"] == "summary"]
    assert summary_events[0]["after_tokens"] < summary_events[0]["before_tokens"]
