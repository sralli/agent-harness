"""The switch: reuse recorded answers for this step and attempt before any mode runs."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel

from harness.core.models.errors import SchemaMismatch
from harness.domain.context import StepContext
from harness.domain.decisions import OUTPUT_SCHEMAS
from harness.domain.keys import inputs_hash, model_call_key
from harness.domain.records import ModelCallRecord
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose
from harness.ports import Clock, ModelCallStore, ModelPort


class ModelSwitch:
    """Wraps the mode chosen at wiring time (fake, replay or live) behind one ModelPort."""

    def __init__(
        self,
        mode_port: ModelPort,
        store: ModelCallStore,
        clock: Clock,
        mode: str,
        model_for: Callable[[Purpose], str],
    ) -> None:
        self._port = mode_port
        self._store = store
        self._clock = clock
        self._mode = mode
        self._model_for = model_for  # the model that serves each purpose in this mode

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        expected = OUTPUT_SCHEMAS[purpose]
        if not issubclass(schema, expected):
            raise SchemaMismatch(
                f"{purpose.value} returns {expected.__name__}, not {schema.__name__}"
            )
        key = model_call_key(ctx, purpose, inputs)
        recorded = await self._store.get(ctx.user_id, key)
        if recorded is not None:
            return schema.model_validate(recorded.output)
        answer = await self._port.decide(purpose, inputs, schema, ctx)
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
                model=self._model_for(purpose),
                output=answer.model_dump(mode="json"),
                created_at=self._clock.now(),
            )
        )
        return answer
