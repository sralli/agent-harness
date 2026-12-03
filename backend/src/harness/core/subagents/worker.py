"""Workers: read-only, and they catch their own errors."""

from __future__ import annotations

from typing import Protocol

from pydantic import ValidationError

from harness.core.subagents.models import CheckResult
from harness.domain.context import StepContext
from harness.domain.decisions import SummarizeOut
from harness.domain.loop import SubagentBrief
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose
from harness.ports import ModelPort


class CheckExecutor(Protocol):
    """Does the checking. Returns a raw JSON answer that must fit `CheckResult`."""

    async def execute(self, ctx: StepContext, brief: SubagentBrief) -> dict[str, object]: ...


class ModelCheckExecutor:
    """Default executor: one `summarize` call over the brief, no tools."""

    def __init__(self, model: ModelPort) -> None:
        self._model = model

    async def execute(self, ctx: StepContext, brief: SubagentBrief) -> dict[str, object]:
        facts: dict[str, object] = {
            "objective": brief.objective,
            "inputs": [str(r) for r in brief.inputs],
            "acceptance": brief.acceptance,
        }
        out = await self._model.decide(
            Purpose.SUMMARIZE, ModelInputs(facts=facts, instructions=""), SummarizeOut, ctx
        )
        return {"summary": out.text}


def worker_context(parent: StepContext, brief: SubagentBrief) -> StepContext:
    """The worker's view: read-only, tied to its parent step and subtask."""
    return parent.model_copy(
        update={
            "step_id": f"{parent.step_id}-{brief.subtask_id[:12]}",
            "parent_step_id": parent.step_id,
            "subtask_id": brief.subtask_id,
            "read_only": True,
        }
    )


class SafeWorker:
    """Runs one brief. Never raises: an error or a bad answer becomes a failed result."""

    def __init__(self, executor: CheckExecutor) -> None:
        self._executor = executor

    async def run(self, ctx: StepContext, brief: SubagentBrief) -> CheckResult | str:
        """A `CheckResult`, or the failure reason as a string."""
        try:
            raw = await self._executor.execute(ctx, brief)
            return CheckResult.model_validate(raw)
        except ValidationError as err:
            return (
                f"invalid result: {err.error_count()} problem(s); workers return CheckResult only"
            )
        except Exception as err:  # noqa: BLE001 - a worker must not take its siblings down
            return f"{type(err).__name__}: {err}"
