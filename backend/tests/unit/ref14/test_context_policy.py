"""REF14: the trim, idle and summary policy, as pure functions of the history."""

from __future__ import annotations

from typing import Any

import pytest

from harness.core.loop.context_policy import ContextSettings, ContextWindow, tokens_of
from harness.domain.errors import MissingSetting

BIG = 4_000  # characters of data in a big tool result: about 1,000 tokens


def row(n: int, size: int = BIG) -> dict[str, Any]:
    return {
        "tool": "docs.read",
        "args": {"doc": f"d{n}"},
        "outcome": "ok",
        "data": {"text": "x" * size},
        "error": None,
    }


def window(**over: int) -> ContextWindow:
    settings = ContextSettings(
        trim_tokens=5_000, keep_recent=2, min_trim_tokens=2_000, summary_tokens=500_000
    )
    return ContextWindow(ContextSettings(**{**settings.__dict__, **over}), base_tokens=500)


def trimmed(plan_rows: list[dict[str, Any]]) -> list[bool]:
    return [bool(r.get("trimmed")) for r in plan_rows]


def test_under_the_trim_threshold_nothing_changes() -> None:
    w, history = window(), [row(i) for i in range(4)]  # about 4,500 tokens
    plan = w.plan(history, idle=False)
    assert plan.compactions == [] and trimmed(plan.view.history) == [False] * 4
    assert plan.view.history == history


def test_past_the_threshold_one_batch_stubs_all_but_the_last_k() -> None:
    w, history = window(), [row(i) for i in range(8)]  # about 8,500 tokens
    plan = w.plan(history, idle=False)
    assert trimmed(plan.view.history) == [True] * 6 + [False] * 2
    [done] = plan.compactions
    assert done.kind == "trim" and done.after_tokens < done.before_tokens
    assert done.before_tokens - done.after_tokens >= 2_000  # the batch freed at least the minimum
    stub = plan.view.history[0]
    assert stub["tool"] == "docs.read" and stub["outcome"] == "ok"
    assert stub["args_summary"] == "doc=d0" and "xxxx" in stub["preview"]
    assert "tool call log" in stub["note"] and "data" not in stub
    assert plan.view.history[-1] == history[-1]  # the last K rows stay whole


def test_a_trim_is_rare_the_next_one_waits_for_a_big_enough_batch() -> None:
    w, history = window(), [row(i) for i in range(8)]
    w.commit(w.plan(history, idle=False))
    history.append(row(8))  # now 3 rows would age out of the K window: one row freed, too little
    assert w.plan(history, idle=False).compactions == []
    history.append(row(9))
    assert w.plan(history, idle=False).compactions == []  # still under the threshold
    history += [row(i) for i in range(10, 16)]
    plan = w.plan(history, idle=False)
    assert [c.kind for c in plan.compactions] == ["trim"]
    assert trimmed(plan.view.history) == [True] * 14 + [False] * 2


def test_the_trim_leaves_the_prefix_stable_between_trims() -> None:
    w, history = window(), [row(i) for i in range(8)]
    first = w.plan(history, idle=False)
    w.commit(first)
    history.append(row(8))
    again = w.plan(history, idle=False)
    assert again.view.history[:6] == first.view.history[:6]  # byte-for-byte, so it stays cached


def test_idle_trims_at_any_size_and_says_so() -> None:
    w, history = window(), [row(i, size=2_000) for i in range(5)]  # about 3,000 tokens
    assert w.plan(history, idle=False).compactions == []
    plan = w.plan(history, idle=True)
    [done] = plan.compactions
    assert done.kind == "idle"
    assert trimmed(plan.view.history) == [True] * 3 + [False] * 2


def test_idle_with_nothing_to_free_does_nothing() -> None:
    tiny = [{**row(i), "data": {"a": 1}} for i in range(5)]
    assert window().plan(tiny, idle=True).compactions == []


def test_over_the_summary_threshold_the_plan_asks_for_one_and_fold_keeps_the_last_k() -> None:
    w, history = window(summary_tokens=3_000), [row(i) for i in range(8)]
    plan = w.plan(history, idle=False)
    assert plan.wants_summary
    folded = w.fold(history, plan, "what happened")
    assert folded.view.summary == "what happened"
    assert folded.view.first_position == 6 and folded.view.history == history[6:]
    assert [c.kind for c in folded.compactions] == ["trim", "summary"]
    w.commit(folded)
    assert w.plan(history, idle=False).wants_summary is False
    history.append(row(8))
    assert w.plan(history, idle=False).view.first_position == 6


def test_the_stable_facts_are_never_part_of_what_is_trimmed() -> None:
    w = ContextWindow(ContextSettings(trim_tokens=100, keep_recent=1, min_trim_tokens=1), 50_000)
    plan = w.plan([row(0), row(1), row(2)], idle=False)
    assert trimmed(plan.view.history) == [True, True, False]
    assert plan.compactions[0].after_tokens >= 50_000  # the base stays in the estimate


def test_settings_come_from_the_environment_with_documented_defaults() -> None:
    d = ContextSettings.from_env({})
    assert (d.trim_tokens, d.keep_recent, d.min_trim_tokens) == (40_000, 6, 20_000)
    assert (d.idle_seconds, d.summary_tokens) == (300, 500_000)
    s = ContextSettings.from_env(
        {"HARNESS_IDLE_COMPACT_SECONDS": "60", "HARNESS_SUMMARY_TOKENS": "900000"}
    )
    assert (s.idle_seconds, s.summary_tokens) == (60, 900_000)
    with pytest.raises(MissingSetting):
        ContextSettings.from_env({"HARNESS_SUMMARY_TOKENS": "lots"})


def test_the_estimate_is_characters_over_four() -> None:
    assert tokens_of("x" * 400) == (400 + 2) // 4
