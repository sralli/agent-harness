"""REF17: a summary the model cannot write skips the fold; the step goes on."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from tests.unit.ref14.test_compaction_runner import Caller, Door, Clock, Rig

from harness.core.loop.context_policy import ContextSettings
from harness.domain.context import StepContext
from harness.domain.errors import EmptyModelReply
from harness.domain.results import ModelInputs
from harness.domain.types import CodeRunStatus, Purpose


class Mute(Caller):
    """Answers the summary request with a tool call and no text, as Claude can."""

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        if purpose is Purpose.SUMMARIZE:
            self.summaries.append(inputs)
            raise EmptyModelReply("the model answered the summary request without text")
        return await super().decide(purpose, inputs, schema, ctx)


async def test_an_empty_summary_keeps_the_trimmed_history_and_the_step_finishes() -> None:
    clock = Clock()
    settings = ContextSettings(
        trim_tokens=10**9, keep_recent=2, min_trim_tokens=1, summary_tokens=3_000
    )
    rig = Rig(Mute(9), settings, Door(clock), clock)
    out: Any = await rig.run()
    assert out.status is CodeRunStatus.OK and len(out.calls) == 9
    kinds = [p["kind"] for _, p in rig.events]
    assert "summary_skipped" in kinds and "summary" not in kinds
    asked = len(rig.caller.summaries)
    assert 1 <= asked < 6  # not asked again on every turn
    assert all(not (s.context and s.context.summary) for s in rig.caller.seen)
