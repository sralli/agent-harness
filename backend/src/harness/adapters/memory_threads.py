"""In-memory chats for tests and the offline path: the same rules as the Postgres ones."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from harness.domain.threads import DEFAULT_TITLE, ThreadRecord, TurnRecord
from harness.ports import Clock


class MemoryThreads:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._rows: dict[str, ThreadRecord] = {}
        self._hidden: set[str] = set()

    async def claim(self, user_id: UUID, thread_id: str) -> bool:
        """Register the thread for this person if new. False when it is another's or hidden."""
        if thread_id not in self._rows:
            await self.create(user_id, thread_id, self._clock.now())
        row = self._rows[thread_id]
        return row.user_id == user_id and thread_id not in self._hidden

    async def create(self, user_id: UUID, thread_id: str, at: datetime) -> ThreadRecord:
        row = ThreadRecord(
            thread_id=thread_id,
            user_id=user_id,
            title=DEFAULT_TITLE,
            named=False,
            created_at=at,
            updated_at=at,
        )
        return self._rows.setdefault(thread_id, row)

    async def list_for_user(self, user_id: UUID) -> list[ThreadRecord]:
        mine = [r for r in self._rows.values() if r.user_id == user_id]
        mine = [r for r in mine if r.thread_id not in self._hidden]
        return sorted(mine, key=lambda r: r.updated_at, reverse=True)

    async def get(self, user_id: UUID, thread_id: str) -> ThreadRecord | None:
        row = self._rows.get(thread_id)
        if row is None or row.user_id != user_id or thread_id in self._hidden:
            return None
        return row

    async def rename(self, user_id: UUID, thread_id: str, title: str) -> bool:
        row = await self.get(user_id, thread_id)
        if row is not None:
            self._rows[thread_id] = row.model_copy(update={"title": title, "named": True})
        return row is not None

    async def hide(self, user_id: UUID, thread_id: str, at: datetime) -> bool:
        found = await self.get(user_id, thread_id) is not None
        if found:
            self._hidden.add(thread_id)
        return found

    async def name_if_new(self, user_id: UUID, thread_id: str, title: str) -> None:
        row = await self.get(user_id, thread_id)
        if row is not None and not row.named:
            self._rows[thread_id] = row.model_copy(update={"title": title, "named": True})

    async def touch(self, user_id: UUID, thread_id: str, at: datetime) -> None:
        row = await self.get(user_id, thread_id)
        if row is not None:
            self._rows[thread_id] = row.model_copy(update={"updated_at": at})


class MemoryTurns:
    def __init__(self) -> None:
        self._rows: dict[str, TurnRecord] = {}

    async def put(self, record: TurnRecord) -> None:
        self._rows[record.run_id] = record

    async def get(self, user_id: UUID, run_id: str) -> TurnRecord | None:
        row = self._rows.get(run_id)
        return row if row is not None and row.user_id == user_id else None

    async def list_for_thread(self, user_id: UUID, thread_id: str) -> list[TurnRecord]:
        return [r for r in self._rows.values() if r.user_id == user_id and r.thread_id == thread_id]
