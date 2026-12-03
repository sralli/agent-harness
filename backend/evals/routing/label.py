"""One-off: ask Opus to label every prompt and write labels.json. Needs ANTHROPIC_API_KEY.

Run once: `cd backend && PYTHONPATH=src:. uv run python -m evals.routing.label`
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime

from pydantic import BaseModel

from evals.routing.run import HERE, LabelFile, load_prompts, route_all
from harness.adapters.models.claude import anthropic_client_factory
from harness.domain.context import StepContext
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

OPUS = "claude-opus-5-5"


class OpusModel:
    """A ModelPort that sends every call to Opus."""

    def __init__(self) -> None:
        self._factory = anthropic_client_factory(os.environ)

    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        messages = [
            ("system", inputs.instructions),
            ("human", json.dumps(inputs.facts, sort_keys=True)),
        ]
        result = await self._factory(OPUS).with_structured_output(schema).ainvoke(messages)
        if isinstance(result, BaseModel):
            return schema.model_validate(result.model_dump())
        return schema.model_validate(result)


def main() -> None:
    labels = asyncio.run(route_all(OpusModel(), load_prompts()))
    out = LabelFile(labeler="opus", recorded=datetime.now(UTC).date().isoformat(), labels=labels)
    (HERE / "labels.json").write_text(out.model_dump_json(indent=2) + "\n")
    print(f"wrote {len(labels)} labels from {OPUS}")


if __name__ == "__main__":
    main()
