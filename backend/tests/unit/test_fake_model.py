"""FakeModel picks a named skill when told to, else the first one offered."""

import pytest
from tests.support import make_ctx

from harness.adapters.fake_model import FakeModel
from harness.domain.decisions import NextActionDecision
from harness.domain.results import ModelInputs
from harness.domain.types import Purpose

OFFERED = ["cite-excerpt@1", "demo-echo@1"]


async def _picked(model: FakeModel, skills: list[str]) -> str | None:
    inputs = ModelInputs(facts={"skills": skills, "phase": "run_skill"}, instructions="")
    out = await model.decide(Purpose.NEXT_ACTION, inputs, NextActionDecision, make_ctx())
    return getattr(out.action, "skill", None)


@pytest.mark.parametrize(
    ("preferred", "expected"),
    [
        ("demo-echo", "demo-echo@1"),  # named skill wins, matched without its @version
        ("not-offered", "cite-excerpt@1"),  # unknown name falls back to the first offered
        (None, "cite-excerpt@1"),  # no preference: first offered
    ],
)
async def test_fake_model_skill_choice(preferred: str | None, expected: str) -> None:
    assert await _picked(FakeModel(preferred_skill=preferred), OFFERED) == expected
