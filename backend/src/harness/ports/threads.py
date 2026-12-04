"""Ports for a person's chats. Every read takes `user_id`; another person's thread is not found."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from harness.domain.threads import ThreadRecord, TurnRecord


class ThreadStore(Protocol):
    async def create(self, user_id: UUID, thread_id: str, at: datetime) -> ThreadRecord:
        """Claim a new thread for this person before its first message."""
        ...

    async def list_for_user(self, user_id: UUID) -> list[ThreadRecord]:
        """The person's visible threads, most recently updated first."""
        ...

    async def get(self, user_id: UUID, thread_id: str) -> ThreadRecord | None:
        """None when the thread is missing, hidden or another person's."""
        ...

    async def rename(self, user_id: UUID, thread_id: str, title: str) -> bool:
        """False when there is no such visible thread."""
        ...

    async def hide(self, user_id: UUID, thread_id: str, at: datetime) -> bool:
        """Soft delete: only the list changes. False when there is no such visible thread."""
        ...

    async def name_if_new(self, user_id: UUID, thread_id: str, title: str) -> None:
        """Set the title from the first message; a named thread keeps its title."""
        ...

    async def touch(self, user_id: UUID, thread_id: str, at: datetime) -> None: ...


class TurnStore(Protocol):
    async def put(self, record: TurnRecord) -> None:
        """Insert the turn, or replace its items and time when the run already has one."""
        ...

    async def get(self, user_id: UUID, run_id: str) -> TurnRecord | None: ...

    async def list_for_thread(self, user_id: UUID, thread_id: str) -> list[TurnRecord]:
        """In the order the runs started."""
        ...
