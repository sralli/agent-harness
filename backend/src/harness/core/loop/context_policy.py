"""Keeping a tool-mode conversation inside a bounded window without losing the prompt cache.

Tool mode resends its whole history each turn. Three steps keep that bounded, each one a rewrite
of the cached prefix and so each one a cache miss, which is why none runs every turn:

* trim: past `trim_tokens`, the data of every older tool result becomes a short stub. It runs
  once, as one batch that must free at least `min_trim_tokens`, then the cache is warm again.
* idle: the provider's cache entry lives about five minutes. A step that asks again after
  `idle_seconds` has a cold cache anyway, so trimming then costs no extra miss and runs at any size.
* summary: when the request is still past `summary_tokens` after trimming, everything but the last
  `keep_recent` exchanges is folded into one summary message.

The size is an estimate (characters / 4), the same for every provider. Nothing here reads the
clock, the model or a store: `ContextWindow.plan` is a pure function of the history and its state.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from harness.domain.errors import MissingSetting
from harness.domain.labels import args_summary
from harness.domain.results import ContextView

CHARS_PER_TOKEN = 4
PREVIEW_CHARS = 120
TRIM_NOTE = "Result trimmed to save context. The full result is in the tool call log."
type Row = dict[str, Any]  # Any: one JSON history row
type Kind = Literal["trim", "idle", "summary", "summary_skipped"]


@dataclass(frozen=True)
class ContextSettings:
    """Thresholds, read from the environment (HARNESS_TRIM_TOKENS and the four after it)."""

    trim_tokens: int = 40_000
    keep_recent: int = 6
    min_trim_tokens: int = 20_000
    idle_seconds: int = 300
    summary_tokens: int = 500_000

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> ContextSettings:
        names = {
            "trim_tokens": "HARNESS_TRIM_TOKENS",
            "keep_recent": "HARNESS_TRIM_KEEP_RECENT",
            "min_trim_tokens": "HARNESS_TRIM_MIN_FREE_TOKENS",
            "idle_seconds": "HARNESS_IDLE_COMPACT_SECONDS",
            "summary_tokens": "HARNESS_SUMMARY_TOKENS",
        }
        values: dict[str, int] = {}
        for field_name, var in names.items():
            raw = env.get(var, "").strip()
            if not raw:
                continue
            if not raw.isdigit() or (int(raw) == 0 and field_name != "idle_seconds"):
                raise MissingSetting(f"{var} must be a positive whole number, not {raw!r}")
            values[field_name] = int(raw)
        return cls(**values)


@dataclass(frozen=True)
class Compaction:
    """One thing the policy did, for the tracker: `kind`, and the estimated size around it."""

    kind: Kind
    before_tokens: int
    after_tokens: int


@dataclass(frozen=True)
class WindowState:
    trimmed: int = 0  # rows below this index (counting from the first kept row) may be stubs
    folded: int = 0  # rows below this absolute position live inside the summary
    summary: str | None = None


@dataclass(frozen=True)
class Plan:
    """What the next request shows, the state that goes with it, and what was done to get there."""

    state: WindowState
    view: ContextView
    compactions: list[Compaction] = field(default_factory=lambda: [])
    wants_summary: bool = False


def tokens_of(value: object) -> int:
    return len(json.dumps(value, sort_keys=True, default=str)) // CHARS_PER_TOKEN


def _preview(row: Row) -> str:
    text = str(row.get("error") or json.dumps(row.get("data"), sort_keys=True, default=str))
    flat = " ".join(text.split())
    return flat if len(flat) <= PREVIEW_CHARS else flat[: PREVIEW_CHARS - 3] + "..."


def stub_of(row: Row) -> Row:
    """The short form of a tool result: tool, one-line arguments, outcome, a one-line preview."""
    return {
        "tool": row["tool"],
        "args": row["args"],
        "args_summary": args_summary(row["args"]),
        "outcome": row["outcome"],
        "preview": _preview(row),
        "trimmed": True,
        "note": TRIM_NOTE,
    }


def shown(row: Row, trimmed: bool) -> Row:
    """`row` as it is sent: the stub when it is trimmed and the stub is the shorter one."""
    if not trimmed:
        return row
    stub = stub_of(row)
    return stub if tokens_of(stub) < tokens_of(row) else row


class ContextWindow:
    """The compaction state of one step's conversation. `plan` proposes, `commit` accepts."""

    def __init__(self, settings: ContextSettings, base_tokens: int) -> None:
        self._s = settings
        self._base = base_tokens  # the stable facts, the system text and the tool list
        self._state = WindowState()
        self._hold = 0  # no summary is asked for until the history is this long

    @property
    def state(self) -> WindowState:
        return self._state

    def commit(self, plan: Plan) -> None:
        self._state = plan.state

    def _kept(self, history: list[Row], state: WindowState) -> list[Row]:
        return history[state.folded :]

    def _view(self, history: list[Row], state: WindowState) -> ContextView:
        kept = self._kept(history, state)
        rows = [shown(r, i < state.trimmed) for i, r in enumerate(kept)]
        return ContextView(history=rows, first_position=state.folded, summary=state.summary)

    def tokens(self, history: list[Row], state: WindowState | None = None) -> int:
        st = state or self._state
        rows = self._view(history, st).history
        return self._base + tokens_of(st.summary) + sum(tokens_of(r) for r in rows)

    def _trim(self, history: list[Row], state: WindowState, idle: bool) -> Plan | None:
        kept = self._kept(history, state)
        upto = len(kept) - self._s.keep_recent  # the last K rows always stay whole
        if upto <= state.trimmed:
            return None
        before = self.tokens(history, state)
        if not idle and before <= self._s.trim_tokens:
            return None
        moved = WindowState(upto, state.folded, state.summary)
        after = self.tokens(history, moved)
        freed = before - after
        if freed <= 0 or (not idle and freed < self._s.min_trim_tokens):
            return None  # too little to be worth a rewrite of the cached prefix
        kind: Kind = "idle" if idle else "trim"
        return Plan(moved, self._view(history, moved), [Compaction(kind, before, after)])

    def plan(self, history: list[Row], idle: bool) -> Plan:
        """The view for the next request. `idle`: the cache is cold, so trim at any size."""
        state = self._state
        trimmed = self._trim(history, state, idle)
        plan = trimmed or Plan(state, self._view(history, state))
        size = self.tokens(history, plan.state)
        foldable = len(history) - plan.state.folded > self._s.keep_recent
        if size > self._s.summary_tokens and foldable and len(history) >= self._hold:
            return Plan(plan.state, plan.view, plan.compactions, wants_summary=True)
        return plan

    def fold(self, history: list[Row], plan: Plan, summary: str) -> Plan:
        """Replace every row but the last K with `summary` (the text the model wrote)."""
        before = self.tokens(history, plan.state)
        through = len(history) - self._s.keep_recent
        state = WindowState(trimmed=0, folded=through, summary=summary)
        # rows kept after a fold start whole: the fold already rewrote the prefix
        after = self.tokens(history, state)
        done = [*plan.compactions, Compaction("summary", before, after)]
        return Plan(state, self._view(history, state), done)

    def skip_summary(self, history: list[Row], plan: Plan) -> Plan:
        """The summary could not be written: keep the trimmed history, say so, and do not ask
        again until `keep_recent` more rows exist."""
        self._hold = len(history) + self._s.keep_recent
        size = self.tokens(history, plan.state)
        done = [*plan.compactions, Compaction("summary_skipped", size, size)]
        return Plan(plan.state, plan.view, done)

    def through(self, history: list[Row]) -> int:
        """The position a summary would cover up to (exclusive): all but the last K rows."""
        return len(history) - self._s.keep_recent
