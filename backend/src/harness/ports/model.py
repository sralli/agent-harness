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
        """Return one answer shaped as `schema`.

        Looks for a recorded answer for (step, attempt-independent call key) first, so a step
        rerun after a crash reuses it. Replay mode raises ReplayMismatch on a missing key.
        """
        ...
