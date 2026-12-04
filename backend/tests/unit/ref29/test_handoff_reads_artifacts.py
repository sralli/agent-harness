"""REF29: after the person picks candidates, the handoff reads what the steps saved, not the
text their code ended with, and a step that saved nothing ends in a clear partial reply."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from tests.support import ALICE
from tests.unit.test_chat_endpoint import Chat, Events, answer_gaps, interrupt_of

from harness.adapters.models import fake_rules
from harness.adapters.models.fake_rules.write_code import write_code_rule
from harness.adapters.plugins.skills import PluginSkills
from harness.domain.context import StepContext
from harness.domain.results import ModelInputs
from harness.domain.types import CodeSource, Purpose, StepStatus

ASK = "Review our patent disclosures: which deserve counsel review?"
POST_SELECTION = ("fill-disclosure-forms", "validate-fields", "build-counsel-packet")
NOTHING = "from harness_sdk import finish\nfinish('I looked at it and saved nothing.')\n"


def prose_ending(code: str) -> str:
    """The same program, but every `finish(...)` ends in a sentence instead of JSON."""
    head = (
        "from harness_sdk import finish as _end\n\n"
        "def _prose(*_a, **_k):\n    _end('Saved the work.')\n\n"
    )
    return head + re.sub(r"\bfinish\(", "_prose(", code)


def model_writes(monkeypatch: pytest.MonkeyPatch, how: Callable[[str], str]) -> None:
    """The fake model writes the post-selection steps' code through `how(reference script)`."""

    def rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
        answer = write_code_rule(inputs, ctx)
        if ctx.phase in ("prepare", "packet") and inputs.reference:
            answer = {**answer, "code": how(inputs.reference)}
        return answer

    rules = {**fake_rules.RULES, Purpose.WRITE_CODE: rule}
    monkeypatch.setattr(fake_rules, "RULES", rules)
    # D41 runs these skills' tested scripts; a skill without `code: script` (a plugin's) is
    # written by the model, which is the path these tests cover
    load = PluginSkills.load
    monkeypatch.setattr(
        PluginSkills,
        "load",
        lambda self, name: load(self, name).model_copy(update={"script_only": False}),
    )


def say_of(events: Events) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


@pytest.mark.asyncio
async def test_prose_ending_code_still_completes_the_handoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_writes(monkeypatch, prose_ending)
    chat = Chat()
    card = interrupt_of(await chat.say("t-h", ASK))
    chosen = {"kind": "answer", "interruptId": card["id"],
              "answer": {"first": "INV-1", "second": "INV-4"}}  # fmt: skip
    approval = await answer_gaps(chat, "t-h", interrupt_of(await chat.resume("t-h", card, chosen)))
    assert approval["reason"] == "approval"  # the card appears: no exception, no replay
    steps = [s for s in await chat.stack.steps.list_for_run(ALICE, card["metadata"]["run_id"])]
    skills = {(s.skill or "").split("@")[0]: s for s in steps if s.skill}
    for name in POST_SELECTION:
        assert skills[name].status is StepStatus.DONE
        assert skills[name].code_source is CodeSource.MODEL  # the model's code, not a fallback
    kinds = {a.kind for a in await chat.stack.artifacts.list_for_user(ALICE)}
    assert {"form", "counsel_packet", "field-validation"} <= kinds


@pytest.mark.asyncio
async def test_code_that_saves_nothing_ends_in_a_partial_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_writes(monkeypatch, lambda _reference: NOTHING)
    chat = Chat()
    handoff: Any = chat.stack.graph._handoff  # pyright: ignore[reportPrivateUsage]
    handoff._script = handoff._code  # the fallback is the same bad code, so nothing can be built
    card = interrupt_of(await chat.say("t-h", ASK))
    chosen = {"kind": "answer", "interruptId": card["id"],
              "answer": {"first": "INV-1", "second": "INV-4"}}  # fmt: skip
    events = await chat.resume("t-h", card, chosen)
    while events[-1]["outcome"]["type"] == "interrupt":
        asked = interrupt_of(events)
        assert asked["id"].startswith("ask-"), "no approval can exist when nothing was built"
        reply = {"kind": "answer", "interruptId": asked["id"], "answer": {"answer": "see inventor"}}
        events = await chat.resume("t-h", asked, reply)
    text = say_of(events)
    assert "Preparing INV-1 failed" in text and "Preparing INV-4 failed" in text
    assert events[-1]["type"] == "RUN_FINISHED"
    assert await chat.stack.approvals.list_pending(ALICE, "t-h") == []
