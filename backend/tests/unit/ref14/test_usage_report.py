"""REF14: the live comparison counts cache reads and writes apart from uncached input."""

from __future__ import annotations

from types import SimpleNamespace

from tests.unit.ref10.test_tool_inputs import ROOT, _load  # pyright: ignore[reportPrivateUsage]


def test_usage_counter_splits_uncached_input_from_cache_reads_and_writes() -> None:
    live = _load("compare_live_ref14", ROOT / "scripts" / "compare_modes_live.py")
    counter = live.UsageCounter()
    meta = {
        "input_tokens": 1_000,  # LangChain: 100 uncached + 800 read + 100 written
        "output_tokens": 50,
        "input_token_details": {
            "cache_read": 800,
            "cache_creation": 0,
            "ephemeral_5m_input_tokens": 100,
        },
    }
    gen = SimpleNamespace(message=SimpleNamespace(usage_metadata=meta))
    counter.on_llm_end(SimpleNamespace(generations=[[gen]]))
    assert (counter.input_tokens, counter.cache_read_tokens, counter.cache_write_tokens) == (
        100,
        800,
        100,
    )
    assert counter.total_input_tokens == 1_000 and counter.output_tokens == 50
    run = live.LiveRun(live.ExecutionMode.TOOLS)
    run.usage = counter
    text = live.report(live.LiveRun(live.ExecutionMode.CODE), run)
    assert "| cache read tokens | 0 | 800 |" in text and "| cache write tokens | 0 | 100 |" in text
