"""Thread ownership for the chat endpoint: the first user to use a thread id owns it."""

from __future__ import annotations

from uuid import UUID


class MemoryThreadOwners:
    def __init__(self) -> None:
        self._owner: dict[str, UUID] = {}

    async def claim(self, user_id: UUID, thread_id: str) -> bool:
        return self._owner.setdefault(thread_id, user_id) == user_id
