"""A request to mark a candidate ready or complete, answered in plain words.

Readiness is computed from the field states of a candidate's forms; no message changes it
(`docs/decision-rules.md`). When a person asks for it anyway, the chat says why the candidate
stays as it is instead of ignoring the message.
"""

from __future__ import annotations

import json
import re
from typing import Any
from uuid import UUID

from harness.api.change_summary import CommandReply
from harness.api.gap_questions import GapQuestions
from harness.domain.records import ArtifactRecord
from harness.domain.types import EntityRef
from harness.ports import ArtifactStore

# The verb must be followed straight away by an invention id or the word candidate/packet, so
# "Set up a complete competitor review" is a request for work, not a readiness request.
ASKS = re.compile(
    r"\b(mark|make|set|declare|call|treat|consider)\s+(?:the\s+|this\s+|that\s+|all\s+|every\s+)?"
    r"(?:INV-\d+|candidates?|packets?)\b[^.!?\n]{0,40}?\b(ready|complete|completed|finished|done)\b",
    re.IGNORECASE,
)
CANDIDATE = re.compile(r"\bINV-\d+\b", re.IGNORECASE)
PACKET = "counsel_packet"
RECORD_PREFIX = "invention-record-"

type Json = dict[str, Any]  # Any: artifact JSON


def _fields(packet: Json, state: str) -> list[str]:
    return sorted(
        name
        for form in packet["forms"]
        for name, status in form["fields"].items()
        if status == state
    )


class ReadinessCommand:
    def __init__(self, artifacts: ArtifactStore, gaps: GapQuestions) -> None:
        self._artifacts = artifacts
        self._gaps = gaps

    @staticmethod
    def matches(message: str) -> bool:
        return ASKS.search(message) is not None

    async def reply(self, user_id: UUID, message: str) -> CommandReply:
        """One sentence per candidate named (all known candidates when none is named)."""
        rows = await self._artifacts.list_for_user(user_id)
        known = sorted(
            {
                str(json.loads(r.content)["invention_id"])
                for r in rows
                if r.kind.startswith(RECORD_PREFIX)
            }
        )
        named = [c.upper() for c in dict.fromkeys(CANDIDATE.findall(message))]
        lines = [await self._line(user_id, rows, c, known) for c in (named or known)]
        if not lines:
            lines = ["There is no candidate to mark yet: nothing has been reviewed in this chat."]
        lines.append(
            "Readiness is worked out from the fields of each form, so a request cannot change it."
        )
        return CommandReply(" ".join(lines))

    async def _line(
        self, user_id: UUID, rows: list[ArtifactRecord], who: str, known: list[str]
    ) -> str:
        if who not in known:
            return f"I have no saved record of {who}, so I cannot call it ready."
        packets = [r for r in rows if r.kind == PACKET and EntityRef(id=who) in r.inputs]
        if not packets:
            return (
                f"{who} stays not ready: it has no counsel packet yet. Select it so its forms "
                "are filled and checked first."
            )
        packet: Json = json.loads(max(packets, key=lambda r: r.version).content)
        readiness = str(packet["readiness"])
        if readiness == "ready":
            return (
                f"{who} is already ready: every field is complete. "
                "A send still needs your approval."
            )
        open_questions = await self._gaps.open(user_id, [who])
        details = [str(q["field"]) for q in open_questions]
        missing, needs = _fields(packet, "missing"), _fields(packet, "needs_counsel")
        reasons: list[str] = []
        if missing:
            reasons.append(f"these fields are still missing: {', '.join(missing)}")
        if details:
            reasons.append(f"its note leaves out: {', '.join(details)}")
        if needs:
            reasons.append(f"these fields need counsel's view: {', '.join(needs)}")
        why = "; ".join(reasons) or "its evidence is not complete"
        return f"{who} stays {readiness.replace('_', ' ')}: {why}."
