"""Reuse layer in front of any ModelPort: look up the call key first, record after answering.

The key is (run, step, attempt, purpose, inputs_hash). A step rerun after a crash has the same
attempt, so it gets the recorded answer. WP09's full model switch keeps this behaviour.
"""

from __future__ import annotations

from pydantic import BaseModel

from harness.domain.context import StepContext
from harness.domain.keys import inputs_hash, model_call_key
from harness.domain.records import ModelCallRecord
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose
from harness.ports import Clock, ModelCallStore, ModelPort


class RecordingModel:
    def __init__(self, inner: ModelPort, store: ModelCallStore, clock: Clock, mode: str) -> None:
        self._inner = inner
        self._store = store
        self._clock = clock
        self._mode = mode

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        key = model_call_key(ctx, purpose, inputs)
        recorded = await self._store.get(ctx.user_id, key)
        if recorded is not None:
            return schema.model_validate(recorded.output)
        answer = await self._inner.decide(purpose, inputs, schema, ctx)
        await self._store.put(
            ModelCallRecord(
                call_key=key,
                run_id=ctx.run_id,
                step_id=ctx.step_id,
                attempt=ctx.attempt,
                user_id=ctx.user_id,
                purpose=purpose.value,
                inputs_hash=inputs_hash(inputs),
                mode=self._mode,
                model=type(self._inner).__name__,
                output=answer.model_dump(mode="json"),
                created_at=self._clock.now(),
            )
        )
        return answer
