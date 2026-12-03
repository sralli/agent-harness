from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from harness.domain.context import StepContext
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose


class ModelPort(Protocol):
    """The model switch. Every model call goes through here."""

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        """Return one answer shaped as `schema` (see `domain.decisions.OUTPUT_SCHEMAS`).

        Reuse key: `domain.keys.model_call_key` = (run, step, attempt, purpose, inputs_hash).
        `attempt` counts deliberate retries only, so a step rerun after a crash has the same key
        and reuses its recorded answer; a deliberate retry has a new key and asks again.
        Replay mode raises ReplayMismatch on a missing key.
        """
        ...
