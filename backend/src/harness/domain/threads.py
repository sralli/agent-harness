"""A person's chats: the thread list row and the stored turn behind each run."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import JsonValue

from harness.domain.records import Record

DEFAULT_TITLE = "New chat"
MAX_TITLE = 60


def title_of(text: str) -> str:
    """The first message trimmed to a title: whitespace folded, cut at a word near 60 characters."""
    folded = " ".join(text.split())
    if len(folded) <= MAX_TITLE:
        return folded
    cut = folded[:MAX_TITLE].rsplit(" ", 1)[0] or folded[:MAX_TITLE]
    return cut.rstrip(".,;:") + "…"


class ThreadRecord(Record):
    """One chat in a person's list. `named` is false until the first message or a rename."""

    thread_id: str
    user_id: UUID
    title: str
    named: bool
    created_at: datetime
    updated_at: datetime


class TurnRecord(Record):
    """What one run showed in the chat. `items` are AG-UI events in wire form (the assistant's
    text as one start, content and end, the cards as CUSTOM events, a typed answer as a
    USER_MESSAGE) in the order they were sent."""

    run_id: str
    thread_id: str
    user_id: UUID
    user_message_id: str
    user_text: str
    items: list[dict[str, JsonValue]]
    created_at: datetime
    updated_at: datetime
