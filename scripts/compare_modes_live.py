"""`make compare-modes-live`: the demo story in code mode and tool mode on live Claude.

Needs ANTHROPIC_API_KEY in the environment; the key is read there only and never written. Without
it the script says so and exits 2. Writes docs/evals/mode-comparison-live.md. Run from `backend/`
with `PYTHONPATH=src:.` (the Makefile does that). It makes real API calls and costs money.
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import demo  # pyright: ignore[reportMissingImports]  # next to this script
from compare_modes import CountingModel  # pyright: ignore[reportMissingImports]
from harness.adapters.models import ClaudeModel
from harness.adapters.models.claude import ChatClient, ClientFactory
from harness.api.code_summary import CodeRow, render
from harness.core.models import ModelSwitch
from harness.domain.types import ExecutionMode
from harness.ports import ModelPort
from langchain_core.callbacks import BaseCallbackHandler

OUT = Path(__file__).resolve().parents[1] / "docs" / "evals" / "mode-comparison-live.md"
NO_KEY = (
    "ANTHROPIC_API_KEY is not set in the environment; nothing run, nothing written."
)


def _one_line(text: object, limit: int = 160) -> str:
    """Errors go into a Markdown table cell: one line, no pipes, bounded length."""
    flat = " ".join(str(text).split()).replace("|", "/")
    return flat if len(flat) <= limit else flat[: limit - 3] + "..."


class UsageCounter(BaseCallbackHandler):
    """A LangChain callback handler: sums the tokens and counts the API calls of every reply."""

    raise_error = False
    run_inline = True

    def __init__(self) -> None:
        super().__init__()
        self.input_tokens = 0  # uncached input: what the API bills at the full rate
        self.cache_read_tokens = 0
        self.cache_write_tokens = 0
        self.output_tokens = 0
        self.api_calls = 0

    @property
    def total_input_tokens(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens

    def on_llm_end(self, response: Any, **_: Any) -> None:  # Any: LangChain LLMResult
        for batch in response.generations:
            for gen in batch:
                self.api_calls += 1
                usage = (
                    getattr(getattr(gen, "message", None), "usage_metadata", None) or {}
                )
                # LangChain reports input_tokens with the cached parts added in; take them back out
                detail = usage.get("input_token_details") or {}
                read = int(detail.get("cache_read", 0))
                write = int(detail.get("cache_creation", 0)) + sum(
                    int(detail.get(k, 0))
                    for k in ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")
                )
                self.cache_read_tokens += read
                self.cache_write_tokens += write
                self.input_tokens += int(usage.get("input_tokens", 0)) - read - write
                self.output_tokens += int(usage.get("output_tokens", 0))


def counting_factory(env: Mapping[str, str], usage: UsageCounter) -> ClientFactory:
    """ChatAnthropic clients that report their tokens to `usage`. The key stays in memory."""

    def make(model: str) -> ChatClient:
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(  # type: ignore[call-arg,arg-type]  # pydantic alias args
            model=model,  # pyright: ignore[reportCallIssue]
            api_key=env["ANTHROPIC_API_KEY"],  # pyright: ignore[reportArgumentType]
            callbacks=[usage],  # pyright: ignore[reportArgumentType]
        )

    return make


@dataclass
class LiveRun:
    mode: ExecutionMode
    seconds: float = 0.0
    usage: UsageCounter = field(default_factory=UsageCounter)
    decisions: Counter[str] = field(default_factory=Counter)
    story: demo.StoryResult | None = None
    error: str | None = None
    unfinished: list[str] = field(default_factory=list)  # steps that did not end done
    saved: Counter[str] = field(
        default_factory=Counter
    )  # artifact kind -> versions saved
    code: list[CodeRow] = field(default_factory=list)  # who wrote each step's code


async def run_mode(mode: ExecutionMode, env: Mapping[str, str]) -> LiveRun:
    run = LiveRun(mode)
    worlds: list[demo.World] = []

    def model_for(world: demo.World) -> ModelPort:
        worlds.append(world)
        claude = ClaudeModel(counting_factory(env, run.usage))
        counter = CountingModel(claude, run.decisions)
        return ModelSwitch(
            counter, world.model_calls, world.clock, "live", ClaudeModel.model_for
        )

    async def observe(w: demo.World, result: demo.StoryResult) -> None:
        run.story = result
        await count_saved(run, w)

    started = time.perf_counter()
    try:
        run.story = await demo.story(model_for, io.StringIO(), mode, observe)
    except Exception as err:  # noqa: BLE001  # a failed story is a result to report, not a crash
        run.error = f"{type(err).__name__}: {err}"
    run.seconds = time.perf_counter() - started
    if run.story is None and worlds:
        await count_saved(run, worlds[0])
        run.unfinished = await unfinished_steps(worlds[0])
    return run


async def unfinished_steps(w: demo.World) -> list[str]:
    """Why a story stopped: every step that did not end done, with its blocker."""
    out: list[str] = []
    for r in await w.runs.list_all():
        for s in await w.steps.list_for_run(r.user_id, r.run_id):
            if s.status.value != "done":
                why = _one_line(s.blocker or s.next_action or "", 200)
                out.append(
                    f"{s.step_id} ({s.skill or s.phase}): {s.status.value}; {why}"
                )
    return out


async def count_saved(run: LiveRun, w: demo.World) -> None:
    run.saved.clear()
    for row in await w.artifacts.list_for_user(demo.USER):
        run.saved[row.kind] += 1
    run.code = await demo.code_table(w)


def _late_send(r: LiveRun) -> str:
    return r.story.old_send.value if r.story else "story did not finish"


def report(code: LiveRun, tools: LiveRun) -> str:
    def row(label: str, f: Any) -> str:  # Any: a getter over LiveRun
        return f"| {label} | {f(code)} | {f(tools)} |"

    def status(r: LiveRun, which: str) -> str:
        if r.story is None:
            return f"no result ({_one_line(r.error)})"
        return r.story.research_status if which == "research" else r.story.patent_status

    lines = [
        "# Tool mode vs code mode: the demo story on live Claude",
        "",
        "Generated by `make compare-modes-live` (`scripts/compare_modes_live.py`). Same fixtures,",
        "prompts, agents and skills; only the execution path differs. Numbers are one run each and",
        "vary between runs.",
        "",
        "| metric | code | tools |",
        "| --- | --- | --- |",
        row("wall-clock seconds", lambda r: f"{r.seconds:.1f}"),
        row("model decisions (harness calls)", lambda r: sum(r.decisions.values())),
        row("API calls (as reported by the client)", lambda r: r.usage.api_calls),
        row("input tokens (uncached)", lambda r: r.usage.input_tokens),
        row("cache read tokens", lambda r: r.usage.cache_read_tokens),
        row("cache write tokens", lambda r: r.usage.cache_write_tokens),
        row("input tokens (all, cached or not)", lambda r: r.usage.total_input_tokens),
        row("output tokens", lambda r: r.usage.output_tokens),
        row("research status", lambda r: status(r, "research")),
        row("patent status", lambda r: status(r, "patent")),
        row("artifacts saved (versions)", lambda r: sum(r.saved.values())),
        row(
            "packets sent (send-once)",
            lambda r: len(r.story.deliveries) if r.story else "story did not finish",
        ),
        row("late send of the old packet", _late_send),
        row(
            "story finished",
            lambda r: "yes" if r.story else f"no: {_one_line(r.error)}",
        ),
        "",
        "## Artifacts saved by kind",
        "",
        "| kind | code | tools |",
        "| --- | --- | --- |",
        *[
            f"| {k} | {code.saved[k]} | {tools.saved[k]} |"
            for k in sorted(set(code.saved) | set(tools.saved))
        ],
        "",
        "## Who wrote the code (code mode)",
        "",
        *[f"    {line}" for line in render(code.code)],
        "",
        "## Differences",
        "",
    ]
    diffs: list[str] = []
    if (code.story is None) != (tools.story is None):
        diffs.append("only one mode finished the story")
    for r in (code, tools):
        if r.error:
            diffs.append(f"{r.mode.value} mode stopped: {_one_line(r.error)}")
            diffs += [
                f"{r.mode.value} mode step not done: {u}" for u in r.unfinished[-8:]
            ]
    for kind in sorted(set(code.saved) | set(tools.saved)):
        if code.saved[kind] != tools.saved[kind]:
            diffs.append(f"{kind}: code {code.saved[kind]}, tools {tools.saved[kind]}")
    if code.story and tools.story:
        for name in ("research_status", "patent_status", "old_send"):
            a, b = getattr(code.story, name), getattr(tools.story, name)
            if a != b:
                diffs.append(f"{name}: code {a}, tools {b}")
        if len(code.story.deliveries) != len(tools.story.deliveries):
            diffs.append("packets sent differ")
    lines += [f"- {d}" for d in diffs] or ["None: both modes ended in the same state."]
    return "\n".join([*lines, ""])


def main(env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    if not env.get("ANTHROPIC_API_KEY"):
        print(NO_KEY, file=sys.stderr)
        return 2
    code = asyncio.run(run_mode(ExecutionMode.CODE, env))
    tools = asyncio.run(run_mode(ExecutionMode.TOOLS, env))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(report(code, tools))
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
