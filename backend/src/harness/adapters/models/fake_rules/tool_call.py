"""tool_call: the fake model for tool mode. It replays a skill's own script as single calls.

Facts: `skill` (name; None for glue), `script` (glue only), `params` (what code mode hands the
script as PARAMS) and `history` (every call made so far with its outcome, data and error).
The script runs in this process against a stand-in for the SDK bridge. Calls already in the
history get their recorded reply; the first call past the history is the answer. A script that
ends gives `finish`; one that raises gives `finish` with an error, as a failed code run does.
So the fake makes exactly the calls code mode makes, in the same order, one per turn.
"""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import harness_sdk
from harness_sdk import client

from harness.domain.context import StepContext
from harness.domain.errors import NotFound
from harness.domain.results import ModelInputs

BACKEND = Path(__file__).resolve().parents[5]
Json = dict[str, Any]  # Any: JSON answer


class _NeedCall(
    BaseException
):  # not an Exception: a script's own `except Exception` must not eat it
    def __init__(self, tool: str, args: Json) -> None:
        super().__init__(tool)
        self.tool, self.call_args = tool, args


@contextmanager
def _bridge(history: list[Json], seen: list[str]) -> Generator[None]:
    """Stand in for the SDK bridge: replay `history`, then stop the script at the next call.

    This swaps module-level names of `harness_sdk` for the length of one synchronous `exec`, so it
    is safe under asyncio (nothing awaits inside) but must never run in two threads at once."""
    turn = 0

    def exchange(tool: str, args: Json) -> Json:
        nonlocal turn
        if turn >= len(history):
            raise _NeedCall(tool, args)
        said = history[turn]
        turn += 1
        if said["tool"] != tool or said["args"] != args:
            raise RuntimeError(f"history differs from the script at call {turn}: {tool}")
        return {"outcome": said["outcome"], "data": said["data"], "error": said["error"]}

    def finish(result: str) -> None:
        seen.append(result)

    saved = (client._exchange, client.finish, harness_sdk.finish)  # pyright: ignore[reportPrivateUsage]
    client._exchange = exchange  # pyright: ignore[reportPrivateUsage]
    client.finish = harness_sdk.finish = finish
    try:
        yield
    finally:
        client._exchange, client.finish, harness_sdk.finish = saved  # pyright: ignore[reportPrivateUsage]


def plan_next(source: str, name: str, params: Json | None, history: list[Json]) -> Json:
    """The next tool call for the script `source` after `history`, or its finish."""
    seen: list[str] = []
    scope: Json = {"__name__": "__main__"}
    if params is not None:
        scope["PARAMS"] = params
    try:
        with _bridge(history, seen):
            exec(compile(source, name, "exec"), scope)  # noqa: S102  # repo skill code, fake only
    except _NeedCall as call:
        return {"action": {"kind": "call_tool", "tool": call.tool, "args": call.call_args}}
    except Exception as exc:  # the script failed, as a code run would  # noqa: BLE001
        return {"action": {"kind": "finish", "error": f"{type(exc).__name__}: {exc}"}}
    return {"action": {"kind": "finish", "result": seen[-1] if seen else ""}}


def tool_call_rule(
    skills_dir: Path | None = None,
) -> Callable[[ModelInputs, StepContext], Json]:
    """The rule for Purpose.TOOL_CALL; `skills_dir` holds `<skill>/scripts/run.py`."""
    root = skills_dir or BACKEND / "skills"

    def rule(inputs: ModelInputs, ctx: StepContext) -> Json:  # noqa: ARG001
        facts = inputs.facts
        history = list(facts.get("history") or [])
        name = facts.get("skill")
        if name is None:  # glue: the script itself states the job (it sets its own PARAMS)
            return plan_next(str(facts["script"]), "glue", None, history)
        path = root / str(name) / "scripts" / "run.py"
        if not path.exists():
            raise NotFound(f"no script for skill {name!r} under {root}")
        return plan_next(path.read_text(), str(path), facts.get("params"), history)

    return rule
