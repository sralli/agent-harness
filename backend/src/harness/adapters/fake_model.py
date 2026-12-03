"""Fake model: deterministic rules per purpose that read the facts given."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from harness.domain.context import StepContext
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

_PATENT_WORDS = ("patent", "invention", "disclosure", "prior art")


class FakeModel:
    async def decide[T: BaseModel](
        self, purpose: Purpose, inputs: ModelInputs, schema: type[T], ctx: StepContext
    ) -> T:
        answer: dict[str, Any] = {}  # Any: JSON answer validated by `schema` below
        if purpose is Purpose.ROUTE:
            text = str(inputs.facts.get("message", "")).lower()
            hit = any(w in text for w in _PATENT_WORDS)
            answer = {"agent": "patent" if hit else "research", "reason": "keyword rules"}
        elif purpose is Purpose.NEXT_ACTION:
            skills = list(inputs.facts.get("skills", []))
            phase = str(inputs.facts.get("phase", "finish"))
            action = (
                {"kind": "run_skill", "skill": skills[0]}
                if skills
                else {"kind": "finish_phase", "phase": phase}
            )
            answer = {"action": action}
        return schema.model_validate(answer)
