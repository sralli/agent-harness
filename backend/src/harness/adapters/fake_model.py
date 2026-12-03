"""Fake model: deterministic rules per purpose that read the facts given."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from harness.domain.context import StepContext
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

_PATENT_WORDS = ("patent", "invention", "disclosure", "prior art")


class FakeModel:
    """`preferred_skill` names the skill the fake picks when several are offered.

    Without it the first offered skill is used. The thin path wires it to demo-echo so
    adding other skill folders does not change which skill the demo runs.
    """

    def __init__(self, preferred_skill: str | None = None) -> None:
        super().__init__()
        self._preferred = preferred_skill

    def _pick(self, skills: list[str]) -> str:
        for ref in skills:
            if self._preferred is not None and ref.split("@", 1)[0] == self._preferred:
                return ref
        return skills[0]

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
                {"kind": "run_skill", "skill": self._pick(skills)}
                if skills
                else {"kind": "finish_phase", "phase": phase}
            )
            answer = {"action": action}
        return schema.model_validate(answer)
